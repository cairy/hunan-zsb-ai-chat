"""意图识别统一入口：三级流水线 → 缺槽判断 → IntentResult。"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

from services.core.types import IntentContext, IntentResult, IntentType, RecognizedIntent
from services.domain.intent.competition_exemption_slots import (
    _ensure_registered as _ensure_competition_registered,
)
from services.domain.intent.exam_pending import _ensure_registered as _ensure_exam_registered
from services.domain.intent.pipeline import resolve_intent_pipeline
from services.domain.intent.slot_detection import detect_missing_slots, build_slot_fill_prompt
from services.domain.intent.types import IntentUnderstandingBackend, PRIMARY_RAG

_intent_logger = logging.getLogger("intent.trace")


def _log_intent(msg: str, **ctx: Any) -> None:
    extra: dict[str, Any] = {}
    if ctx:
        extra["chat_ctx"] = json.dumps(ctx, ensure_ascii=False, default=str)
    _intent_logger.info(msg, extra=extra)


_ensure_exam_registered()
_ensure_competition_registered()


async def resolve_intent(
    user_text: str,
    context: IntentContext,
    intent_backend: Optional[IntentUnderstandingBackend] = None,
) -> IntentResult:
    """
    意图识别统一入口。

    参数：
        user_text: 用户本轮输入原文
        context: IntentContext（含 history_summary + last_intent）
        intent_backend: 可选的结构化意图后端
    返回：
        IntentResult：包含 IntentType、recognized 列表、RAG Query 等
    """
    t = (user_text or "").strip()

    # L1 + L2 流水线
    pip = await resolve_intent_pipeline(t)

    _log_intent(
        f"intent.pipeline stage={pip.trace.stage} outcome={pip.outcome} "
        f"score={pip.trace.top_score} margin={pip.trace.margin}",
        stage=pip.trace.stage,
        outcome=pip.outcome,
        score=pip.trace.top_score,
        margin=pip.trace.margin,
        pattern_name=pip.trace.pattern_name,
    )

    # L2 低置信 fallback
    if pip.outcome == "fallback_rag":
        _log_intent(
            f"intent.decision type=KNOWLEDGE_QUERY reason=fallback_rag "
            f"stage={pip.trace.stage}",
            decision="KNOWLEDGE_QUERY",
            reason="fallback_rag",
            stage=pip.trace.stage,
        )
        return IntentResult(
            type=IntentType.KNOWLEDGE_QUERY,
            rag_query=user_text,
            confidence=pip.trace.top_score or 0.0,
            rewrite_suggested=pip.rewrite_suggested,
        )

    recognized: Optional[RecognizedIntent] = None
    usage: Dict[str, int] = {}

    if pip.outcome == "structured_ready":
        recognized = pip.structured
        if recognized:
            _log_intent(
                f"intent.level=l3 skip=llm reason=structured_ready "
                f"primary={recognized.primary} slots={dict(recognized.slots)}",
                level="l3",
                skip="llm",
                reason="structured_ready",
                primary=recognized.primary,
                slots=dict(recognized.slots),
            )
    elif pip.outcome == "need_llm" and intent_backend is not None:
        hint: Dict[str, Any] = {"history_summary": context.history_summary}
        if context.last_intent:
            hint["last_intent_context"] = {
                "primary": context.last_intent.primary,
                "slots": dict(context.last_intent.slots),
            }
        if pip.retrieval_hits:
            hint["intent_retrieval_hits"] = pip.retrieval_hits

        _log_intent(
            f"intent.level=l3 enter=llm_backend hits={len(pip.retrieval_hits or [])}",
            level="l3",
            enter="llm_backend",
            hits=len(pip.retrieval_hits or []),
        )

        try:
            llm_intents = await intent_backend.understand(user_text, hint)

            for i, ri in enumerate(llm_intents):
                _log_intent(
                    f"intent.level=l3 llm_result idx={i} "
                    f"primary={ri.primary} slots={dict(ri.slots)} "
                    f"confidence={ri.confidence}",
                    level="l3",
                    llm_result_idx=i,
                    primary=ri.primary,
                    slots=dict(ri.slots),
                    confidence=ri.confidence,
                )

            # 分离 data 意图和 rag 意图
            data_intents = [ri for ri in llm_intents if ri.primary != PRIMARY_RAG]
            rag_intents = [ri for ri in llm_intents if ri.primary == PRIMARY_RAG]

            # 多意图：同时包含 data + rag → HYBRID
            if data_intents and rag_intents:
                rag_query = rag_intents[0].slots.get("query") or user_text
                _log_intent(
                    f"intent.level=l3 multi_intent=data+rag "
                    f"data_primary={data_intents[0].primary} "
                    f"rag_query={rag_query!r} → type=HYBRID",
                    level="l3",
                    multi_intent="data+rag",
                    data_primary=data_intents[0].primary,
                    rag_query=rag_query,
                    outcome="HYBRID",
                )
                return IntentResult(
                    type=IntentType.HYBRID,
                    recognized=data_intents,
                    rag_query=rag_query,
                    usage=usage,
                )

            # 单意图：取第一个非 rag，或第一个意图
            if data_intents:
                recognized = data_intents[0]
            elif llm_intents:
                recognized = llm_intents[0]

            if recognized and recognized.raw_model_usage:
                u = recognized.raw_model_usage
                usage = {
                    "prompt_tokens": int(u.get("prompt_tokens", 0) or 0),
                    "completion_tokens": int(u.get("completion_tokens", 0) or 0),
                    "total_tokens": int(u.get("total_tokens", 0) or 0),
                }
        except Exception as e:
            _log_intent(
                f"intent.level=l3 fail=llm_backend error={e}",
                level="l3", fail="llm_backend", error=str(e),
            )
            return IntentResult(
                type=IntentType.KNOWLEDGE_QUERY,
                rag_query=user_text,
            )

    # 无法得到 recognized，回落 RAG
    if recognized is None:
        _log_intent(
            "intent.decision type=KNOWLEDGE_QUERY reason=recognized_none",
            decision="KNOWLEDGE_QUERY", reason="recognized_none",
        )
        return IntentResult(
            type=IntentType.KNOWLEDGE_QUERY,
            rag_query=user_text,
            confidence=0.0,
        )

    # 显式标记为 RAG 意图
    if recognized.primary == PRIMARY_RAG:
        rag_query = recognized.slots.get("query") or user_text
        _log_intent(
            f"intent.decision type=KNOWLEDGE_QUERY reason=primary_rag "
            f"rag_query={rag_query!r}",
            decision="KNOWLEDGE_QUERY", reason="primary_rag", rag_query=rag_query,
        )
        return IntentResult(
            type=IntentType.KNOWLEDGE_QUERY,
            rag_query=rag_query,
            recognized=None,
            usage=usage,
            confidence=recognized.confidence,
        )

    # DATA_QUERY：检测缺槽
    missing = detect_missing_slots(recognized)
    if missing:
        fill_prompt = build_slot_fill_prompt(recognized, missing, user_text, context)
        _log_intent(
            f"intent.level=post missing_slots={missing} "
            f"primary={recognized.primary} decision=slot_fill",
            level="post",
            missing_slots=missing,
            primary=recognized.primary,
            decision="slot_fill",
        )
        return IntentResult(
            type=IntentType.DATA_QUERY,
            recognized=[recognized],
            fill_prompt=fill_prompt,
            missing_slots=missing,
            usage=usage,
            confidence=recognized.confidence,
        )

    # 槽位完整
    _log_intent(
        f"intent.summary type=DATA_QUERY path={pip.trace.stage} "
        f"primary={recognized.primary} slots={dict(recognized.slots)} "
        f"confidence={recognized.confidence}",
        summary=True,
        type="DATA_QUERY",
        path=pip.trace.stage,
        primary=recognized.primary,
        slots=dict(recognized.slots),
        confidence=recognized.confidence,
    )
    return IntentResult(
        type=IntentType.DATA_QUERY,
        recognized=[recognized],
        usage=usage,
        confidence=recognized.confidence,
    )
