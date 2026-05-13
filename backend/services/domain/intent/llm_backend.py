"""
OpenAI 兼容 API：小温度 JSON 意图解析；失败时返回 primary=rag，不抛给上层。
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from config.typed_settings import get_settings

from services.domain.intent.prompts import INTENT_JSON_SYSTEM
from services.core.types import RecognizedIntent
from services.domain.intent.types import (
    PRIMARY_RAG,
    PRIMARY_ZYDK,
    PRIMARY_EXAM_SUBJECTS,
    PRIMARY_KEY_SCHEDULE,
    PRIMARY_ENROLLMENT_SCHOOLS,
    PRIMARY_COMPETITION_EXEMPTION,
)

if TYPE_CHECKING:
    from services.core.llm.service import LLMService

_JSON_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


def parse_intent_json_payload(raw: str) -> Optional[dict]:
    s = (raw or "").strip()
    s = _JSON_FENCE.sub("", s).strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        # 再试：截取首尾花括号
        a, b = s.find("{"), s.rfind("}")
        if 0 <= a < b:
            try:
                return json.loads(s[a : b + 1])
            except json.JSONDecodeError:
                return None
        return None


def _parse_single_intent(data: dict, raw_usage: Dict[str, int]) -> Optional[RecognizedIntent]:
    """解析单意图字典为 RecognizedIntent。"""
    if not data or not isinstance(data, dict):
        return None
    pr = (data.get("primary") or "").strip().lower()
    valid_primaries = {
        PRIMARY_ZYDK,
        PRIMARY_RAG,
        PRIMARY_EXAM_SUBJECTS,
        PRIMARY_KEY_SCHEDULE,
        PRIMARY_ENROLLMENT_SCHOOLS,
        PRIMARY_COMPETITION_EXEMPTION,
    }
    if pr not in valid_primaries:
        pr = PRIMARY_RAG
    conf = data.get("confidence")
    try:
        cf = float(conf) if conf is not None else 0.5
    except (TypeError, ValueError):
        cf = 0.5
    cf = max(0.0, min(1.0, cf))
    slots: Dict[str, str] = {}
    raw_slots = data.get("slots")
    if isinstance(raw_slots, dict):
        for k, v in raw_slots.items():
            if v is not None and str(v).strip():
                slots[str(k).strip()] = str(v).strip()
    return RecognizedIntent(
        primary=pr,
        slots=slots,
        confidence=cf,
        raw_model_usage=raw_usage,
    )


class LlmJsonIntentBackend:
    def __init__(self, llm: "LLMService"):
        self._llm = llm

    async def understand(
        self, user_text: str, hint: Dict[str, Any]
    ) -> List[RecognizedIntent]:
        user_block = f"用户原句：\n{(user_text or '').strip()}\n"
        if hint.get("last_intent_context"):
            user_block += f"\n会话提示（可忽略若与当前句无关）：\n{hint['last_intent_context']}\n"
        hits = hint.get("intent_retrieval_hits")
        if isinstance(hits, list) and hits:
            user_block += (
                "\n下列意图范例来自向量检索（按相似度排序），可作槽位与分支参考：\n"
                f"{json.dumps(hits, ensure_ascii=False)}\n"
            )

        messages = [{"role": "user", "content": user_block}]
        s = get_settings()
        try:
            result = await self._llm.chat_completion(
                messages=messages,
                model=s.intent_llm_model,
                temperature=s.intent_llm_temperature,
                top_p=s.intent_llm_top_p,
                max_tokens=s.intent_llm_max_tokens,
                system_prompt=INTENT_JSON_SYSTEM,
                seed=s.intent_llm_seed,
                response_format={"type": "json_object"},
            )
        except Exception as first:
            if get_settings().debug:
                print(f"[IntentLLM] json_object 可能不支持，重试: {first!r}")
            try:
                result = await self._llm.chat_completion(
                    messages=messages,
                    model=s.intent_llm_model,
                    temperature=s.intent_llm_temperature,
                    top_p=s.intent_llm_top_p,
                    max_tokens=s.intent_llm_max_tokens,
                    system_prompt=INTENT_JSON_SYSTEM,
                    seed=s.intent_llm_seed,
                )
            except Exception as second:
                if get_settings().debug:
                    print(f"[IntentLLM] 失败: {second!r}")
                return [RecognizedIntent(primary=PRIMARY_RAG, confidence=0.0, raw_model_usage={})]

        answer = (result or {}).get("answer") or ""
        usage = (result or {}).get("usage") or {}
        raw_usage = {
            "prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
            "completion_tokens": int(usage.get("completion_tokens", 0) or 0),
            "total_tokens": int(usage.get("total_tokens", 0) or 0),
        }

        data = parse_intent_json_payload(answer)
        if not data or not isinstance(data, dict):
            return [RecognizedIntent(primary=PRIMARY_RAG, confidence=0.0, raw_model_usage=raw_usage)]

        # 多意图数组
        intents_raw = data.get("intents")
        if isinstance(intents_raw, list) and len(intents_raw) >= 2:
            results = []
            for item in intents_raw:
                ri = _parse_single_intent(item, raw_usage)
                if ri:
                    results.append(ri)
            return results if results else [RecognizedIntent(primary=PRIMARY_RAG, confidence=0.0, raw_model_usage=raw_usage)]

        single = _parse_single_intent(data, raw_usage)
        return [single] if single else [RecognizedIntent(primary=PRIMARY_RAG, confidence=0.0, raw_model_usage=raw_usage)]
