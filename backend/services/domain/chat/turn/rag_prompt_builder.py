"""RAG 提示词构建与上下文组装。"""

from __future__ import annotations

import logging
from typing import Any, List, Optional, Tuple

from config.app import CHAT_MAX_ESTIMATED_PROMPT_TOKENS, CHAT_HISTORY_LIMIT
from config.prompts import (
    build_base_system_prompt,
    build_rag_no_reference_prompt,
    build_rag_system_prompt as compose_rag_system_prompt,
)
from config.typed_settings import get_settings
from repositories.message_repo import MessageRepository
from services.core.postprocess.prompt_budget import trim_for_prompt_budget
from services.infra.database import get_db_session
from services.knowledge.service import KnowledgeService
from services.core.rag.signals import (
    is_eligibility_focus_query,
    is_exam_subjects_focus_query,
    is_time_focus_query,
)
from services.core.rag.context_builder import build_rag_snapshot
from services.core.rag.circuit_breaker import get_rag_circuit

logger = logging.getLogger("chat.rag_prompt")


async def build_rag_system_prompt(
    knowledge_service: KnowledgeService, query: str
) -> Tuple[str, List[dict]]:
    circ = get_rag_circuit()
    if circ.is_open():
        return build_base_system_prompt(), []
    try:
        # 经 KnowledgeService 拉检索结果并拼上下文与 sources；再与本函数内 prompt 模板组合后交主 LLM。
        snapshot = await build_rag_snapshot(knowledge_service, query)
        search_context = snapshot.search_context
        context = snapshot.context
        sources = snapshot.sources

        if get_settings().debug:
            first_source = sources[0]["title"] if sources else None
            logger.debug(
                "Prompt 检索详情 query=%s method=%s before_rerank=%s after_threshold=%s "
                "after_rerank=%s threshold_applied=%s sources_count=%s first_source=%s",
                query,
                getattr(search_context, "retrieval_method", ""),
                getattr(search_context, "results_before_rerank", None),
                getattr(search_context, "results_after_threshold", None),
                getattr(search_context, "results_after_rerank", None),
                getattr(search_context, "threshold_applied", None),
                len(sources),
                first_source,
            )

        usability = snapshot.usability
        has_usable = bool(usability.get("usable"))
        exam_intent = is_exam_subjects_focus_query(query)
        elig_intent = is_eligibility_focus_query(query)
        time_intent = is_time_focus_query(query) and not exam_intent
        if not has_usable:
            system_prompt = build_rag_no_reference_prompt(
                query,
                exam_subjects_intent=exam_intent,
                eligibility_intent=elig_intent,
                time_intent=time_intent,
            )
            sources = []
        else:
            system_prompt = compose_rag_system_prompt(
                context=context,
                question=query,
                exam_subjects_intent=exam_intent,
                eligibility_intent=elig_intent,
                time_intent=time_intent,
            )
        if get_settings().debug:
            logger.debug(
                "可用上下文判定 query=%s has_usable=%s reason=%s policy_chars=%s "
                "non_empty_results=%s valid_sources=%s",
                query,
                has_usable,
                usability.get("reason"),
                usability.get("policy_chars"),
                usability.get("non_empty_results"),
                usability.get("valid_sources"),
            )

        circ.record_success()
        return system_prompt, sources

    except Exception as e:
        circ.record_failure()
        logger.warning(
            "RAG 检索失败，回退到基础模式: %s",
            e,
            exc_info=True,
        )
        return build_base_system_prompt(), []


async def build_rag_payload(
    *,
    knowledge_service: Optional[KnowledgeService],
    use_rag: bool,
    message: str,
    session_id: str,
    db_session: Any,
    history_limit: int | None = None,
    max_tokens: int | None = None,
) -> Tuple[str, List[dict], List[dict], List[Any]]:
    """
    单轮 RAG + Prompt 预算裁剪后的 LLM 输入，供 /chat 与 /chat/stream 共用。

    返回 ``(system_prompt_trimmed, messages_trimmed, sources, history_messages)``。
    ``history_messages`` 用于首轮缓存等逻辑；messages 固定为当前轮 user。
    """
    _hist_limit = history_limit if history_limit is not None else CHAT_HISTORY_LIMIT
    if db_session:
        message_repo = MessageRepository(db_session)
        history_messages = message_repo.get_recent_messages(
            session_id=session_id, limit=_hist_limit
        )
    else:
        with get_db_session() as session:
            message_repo = MessageRepository(session)
            history_messages = message_repo.get_recent_messages(
                session_id=session_id, limit=_hist_limit
            )

    context: List[dict] = [{"role": "user", "content": message}]

    if use_rag and knowledge_service:
        system_prompt, sources = await build_rag_system_prompt(knowledge_service, message)
    else:
        system_prompt = build_base_system_prompt()
        sources = []

    sp_trimmed, ctx_trimmed = _apply_prompt_budget(system_prompt, context, max_tokens=max_tokens)
    return sp_trimmed, ctx_trimmed, sources, history_messages


def _apply_prompt_budget(
    system_prompt: str,
    context_messages: list[dict],
    max_tokens: int | None = None,
) -> tuple[str, list[dict]]:
    """按配置估算 token 并裁剪（内联自原 shared.apply_prompt_budget）。"""
    from config.typed_settings import get_settings

    mt = max_tokens if max_tokens is not None else int(get_settings().llm_max_tokens or 1024)
    raw_reserve = mt + 256
    cap_hint = int(CHAT_MAX_ESTIMATED_PROMPT_TOKENS)
    reserve = min(raw_reserve, max(1536, cap_hint // 2))
    return trim_for_prompt_budget(
        system_prompt,
        context_messages,
        max_prompt_tokens=CHAT_MAX_ESTIMATED_PROMPT_TOKENS,
        completion_reserve_tokens=reserve,
    )


__all__ = [
    "build_rag_payload",
    "build_rag_system_prompt",
]
