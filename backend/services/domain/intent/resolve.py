"""意图识别统一入口：直接调用 classify_intent，不再走分级流水线。"""

from __future__ import annotations

import json
import logging
from typing import Any

from services.core.types import IntentContext, IntentResult, IntentType

_intent_logger = logging.getLogger("intent.trace")


def _log_intent(msg: str, **ctx: Any) -> None:
    extra: dict[str, Any] = {}
    if ctx:
        extra["chat_ctx"] = json.dumps(ctx, ensure_ascii=False, default=str)
    _intent_logger.info(msg, extra=extra)


async def resolve_intent(
    user_text: str,
    context: IntentContext,
    llm_service: Any = None,
) -> IntentResult:
    """意图识别统一入口。

    Args:
        user_text: 用户本轮输入原文。
        context: IntentContext（含 history_summary + last_intent）。
        llm_service: LLM 服务实例；为 None 时直接返回 KNOWLEDGE_QUERY。

    Returns:
        IntentResult
    """
    t = (user_text or "").strip()

    # LLM 不可用：直接走 RAG，避免阻塞
    if llm_service is None:
        _log_intent("intent.resolve llm_none → KNOWLEDGE_QUERY", reason="llm_none")
        return IntentResult(type=IntentType.KNOWLEDGE_QUERY, rag_query=t)

    from services.domain.intent.classify import classify_intent

    try:
        result = await classify_intent(t, context, llm_service)
        if result is not None:
            _log_intent(
                f"intent.resolve classified type={result.type.value}",
                type=result.type.value,
                primary=(
                    result.recognized[0].primary
                    if result.recognized else "rag"
                ),
                slots=(
                    result.recognized[0].slots
                    if result.recognized else {}
                ),
            )
            return result
    except Exception as e:
        _log_intent(
            f"intent.resolve classify_error={e} → KNOWLEDGE_QUERY",
            error=str(e),
        )

    # classify 失败或返回 None：降级到 KNOWLEDGE_QUERY
    return IntentResult(type=IntentType.KNOWLEDGE_QUERY, rag_query=t)
