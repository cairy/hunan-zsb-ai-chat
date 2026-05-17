"""单一 LLM 调用意图分类器：替代旧 L0→L1→L2→L3 四级流水线。"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, Optional

from config.typed_settings import get_settings
from services.core.types import IntentContext, IntentResult, IntentType, RecognizedIntent
from services.domain.intent.classify_prompt import INTENT_CLASSIFY_SYSTEM
from services.domain.intent.slot_detection import detect_missing_slots, build_slot_fill_prompt
from services.domain.intent.types import PRIMARY_RAG

logger = logging.getLogger("intent.classify")

_JSON_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


def _parse_classify_json(raw: str) -> Optional[dict]:
    """清洗并解析 classify JSON 输出。"""
    s = (raw or "").strip()
    s = _JSON_FENCE.sub("", s).strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        a, b = s.find("{"), s.rfind("}")
        if 0 <= a < b:
            try:
                return json.loads(s[a : b + 1])
            except json.JSONDecodeError:
                return None
        return None


def _to_intent_result(
    data: dict,
    user_text: str,
    context: IntentContext,
    raw_usage: Dict[str, int],
) -> IntentResult:
    """将 classify JSON 输出转换为 IntentResult。"""
    intent_type = (data.get("intent_type") or "").strip().lower()
    primary = (data.get("primary") or "").strip().lower()
    slots_raw = data.get("slots") or {}
    if isinstance(slots_raw, dict):
        slots = {
            str(k): str(v).strip()
            for k, v in slots_raw.items()
            if v is not None and str(v).strip()
        }
    else:
        slots = {}
    rag_query = (data.get("rag_query") or "").strip() or user_text

    if intent_type == "data_query":
        itype = IntentType.DATA_QUERY
    elif intent_type == "hybrid":
        itype = IntentType.HYBRID
    else:
        itype = IntentType.KNOWLEDGE_QUERY

    usage = {
        "prompt_tokens": int(raw_usage.get("prompt_tokens", 0) or 0),
        "completion_tokens": int(raw_usage.get("completion_tokens", 0) or 0),
        "total_tokens": int(raw_usage.get("total_tokens", 0) or 0),
    }

    # 知识类查询：不需要 RecognizedIntent，直接返回 RAG 路由
    if itype == IntentType.KNOWLEDGE_QUERY or primary == PRIMARY_RAG:
        return IntentResult(
            type=IntentType.KNOWLEDGE_QUERY,
            rag_query=rag_query,
            usage=usage,
            confidence=float(data.get("confidence", 0.0) or 0.0),
        )

    # data_query 或 hybrid：构造 RecognizedIntent 并做缺槽检测
    recognized = RecognizedIntent(
        primary=primary,
        slots=slots,
        confidence=float(data.get("confidence", 0.0) or 0.0),
        raw_model_usage=raw_usage,
    )

    missing = detect_missing_slots(recognized)
    if missing:
        fill_prompt = build_slot_fill_prompt(recognized, missing, user_text, context)
        return IntentResult(
            type=IntentType.DATA_QUERY,
            recognized=[recognized],
            fill_prompt=fill_prompt,
            missing_slots=missing,
            usage=usage,
            confidence=recognized.confidence,
        )

    if itype == IntentType.HYBRID:
        return IntentResult(
            type=IntentType.HYBRID,
            recognized=[recognized],
            rag_query=rag_query,
            usage=usage,
            confidence=recognized.confidence,
        )

    return IntentResult(
        type=IntentType.DATA_QUERY,
        recognized=[recognized],
        usage=usage,
        confidence=recognized.confidence,
    )


async def classify_intent(
    user_text: str,
    context: IntentContext,
    llm_service: Any,
) -> Optional[IntentResult]:
    """单一 LLM 调用，直接输出 IntentResult。

    Args:
        user_text: 用户本轮输入原文。
        context: 当前对话上下文。
        llm_service: LLM 服务实例。

    Returns:
        IntentResult；任何异常向上抛出，由调用方决定是否降级。
    """
    t = (user_text or "").strip()
    if not t:
        return IntentResult(type=IntentType.KNOWLEDGE_QUERY, rag_query="")

    user_block = f"用户原句：\n{t}\n"
    if context.history_summary:
        user_block += f"\n对话历史摘要：\n{context.history_summary}\n"
    if context.last_intent:
        user_block += (
            f"\n上轮意图：{context.last_intent.primary} "
            f"槽位：{dict(context.last_intent.slots)}\n"
        )

    messages = [{"role": "user", "content": user_block}]
    s = get_settings()
    model = (s.intent_llm_model or s.llm_model).strip()

    result = None
    try:
        result = await llm_service.chat_completion(
            messages=messages,
            model=model,
            temperature=s.intent_llm_temperature,
            top_p=s.intent_llm_top_p,
            max_tokens=s.intent_llm_max_tokens,
            system_prompt=INTENT_CLASSIFY_SYSTEM,
            seed=s.intent_llm_seed,
            response_format={"type": "json_object"},
        )
    except Exception as first:
        logger.warning("模型可能不支持 json_object 响应格式，正在尝试不带格式限制重试... (错误: %s)", first)
        result = await llm_service.chat_completion(
            messages=messages,
            model=model,
            temperature=s.intent_llm_temperature,
            top_p=s.intent_llm_top_p,
            max_tokens=s.intent_llm_max_tokens,
            system_prompt=INTENT_CLASSIFY_SYSTEM,
            seed=s.intent_llm_seed,
        )

    answer = (result or {}).get("answer") or ""
    usage = (result or {}).get("usage") or {}
    raw_usage = {
        "prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
        "completion_tokens": int(usage.get("completion_tokens", 0) or 0),
        "total_tokens": int(usage.get("total_tokens", 0) or 0),
    }

    data = _parse_classify_json(answer)
    if not data or not isinstance(data, dict):
        logger.warning("意图分类 JSON 解析失败，原始输出: %s", answer[:200])
        return None

    logger.info(
        "intent.classify raw_type=%s primary=%s slots=%s",
        data.get("intent_type"),
        data.get("primary"),
        data.get("slots"),
    )

    return _to_intent_result(data, user_text, context, raw_usage)
