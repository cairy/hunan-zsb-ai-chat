"""classify_intent 与 resolve_intent 单元测试。"""

from __future__ import annotations

import json
from typing import Any, Dict

import pytest

from config.typed_settings import reset_settings_cache
from services.core.types import IntentContext, IntentType
from services.domain.intent.classify import _parse_classify_json, _to_intent_result, classify_intent
from services.domain.intent.resolve import resolve_intent
from services.domain.intent.slot_detection import (
    register_required_slots,
    reset_slot_registries_for_tests,
)


def setup_module():
    reset_settings_cache()
    reset_slot_registries_for_tests()


def teardown_module():
    reset_settings_cache()
    reset_slot_registries_for_tests()


class _MockLLM:
    """模拟 LLM 服务。"""

    def __init__(self, response_data: Dict[str, Any], usage: Dict[str, int] | None = None):
        self._response = response_data
        self._usage = usage or {
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
        }

    async def chat_completion(self, **kwargs) -> Dict[str, Any]:
        return {
            "answer": json.dumps(self._response),
            "usage": self._usage,
        }


class _FailLLM:
    async def chat_completion(self, **kwargs) -> Dict[str, Any]:
        raise RuntimeError("LLM 不可用")


# ── _parse_classify_json ────────────────────────────────────────────────────


def test_parse_classify_json_normal():
    assert _parse_classify_json('{"intent_type": "knowledge_query"}') == {
        "intent_type": "knowledge_query"
    }


def test_parse_classify_json_with_fence():
    raw = '```json\n{"intent_type": "data_query"}\n```'
    assert _parse_classify_json(raw) == {"intent_type": "data_query"}


def test_parse_classify_json_truncate():
    raw = 'some prefix {"a": 1} some suffix'
    assert _parse_classify_json(raw) == {"a": 1}


def test_parse_classify_json_empty():
    assert _parse_classify_json("") is None
    assert _parse_classify_json("   ") is None


# ── _to_intent_result ───────────────────────────────────────────────────────


def test_to_intent_result_knowledge_query():
    data = {
        "intent_type": "knowledge_query",
        "primary": "rag",
        "slots": {},
        "rag_query": "免试计划需要什么条件",
        "reasoning": "用户询问政策条件",
    }
    ctx = IntentContext()
    result = _to_intent_result(data, "免试计划需要什么条件", ctx, {})
    assert result.type == IntentType.KNOWLEDGE_QUERY
    assert result.rag_query == "免试计划需要什么条件"
    assert result.recognized is None


def test_to_intent_result_data_query_complete():
    data = {
        "intent_type": "data_query",
        "primary": "exam_subjects",
        "slots": {"school": "长沙理工大学", "major": "计算机科学与技术"},
        "rag_query": "",
        "reasoning": "用户询问考试科目",
    }
    ctx = IntentContext()
    result = _to_intent_result(data, "长沙理工计算机考什么", ctx, {})
    assert result.type == IntentType.DATA_QUERY
    assert result.recognized is not None
    assert result.recognized[0].primary == "exam_subjects"
    assert result.fill_prompt is None


def test_to_intent_result_data_query_missing_slots():
    register_required_slots("zydk", {"zkzy_hint"})
    data = {
        "intent_type": "data_query",
        "primary": "zydk",
        "slots": {},
        "rag_query": "",
        "reasoning": "用户询问专本专业对应",
    }
    ctx = IntentContext()
    result = _to_intent_result(data, "中药学可以报什么", ctx, {})
    assert result.type == IntentType.DATA_QUERY
    assert result.fill_prompt is not None
    assert result.missing_slots == ["zkzy_hint"]


def test_to_intent_result_hybrid():
    data = {
        "intent_type": "hybrid",
        "primary": "exam_subjects",
        "slots": {"school": "长沙理工大学", "major": "计算机"},
        "rag_query": "长沙理工专升本报名条件",
        "reasoning": "用户同时问科目和条件",
    }
    ctx = IntentContext()
    result = _to_intent_result(data, "长沙理工计算机考什么，报名条件是什么", ctx, {})
    assert result.type == IntentType.HYBRID
    assert result.recognized is not None
    assert result.rag_query == "长沙理工专升本报名条件"


# ── classify_intent ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_classify_intent_success():
    mock_llm = _MockLLM({
        "intent_type": "knowledge_query",
        "primary": "rag",
        "slots": {},
        "rag_query": "免试政策",
        "reasoning": "政策问题",
    })
    ctx = IntentContext()
    result = await classify_intent("免试计划需要什么条件", ctx, mock_llm)
    assert result is not None
    assert result.type == IntentType.KNOWLEDGE_QUERY


@pytest.mark.asyncio
async def test_classify_intent_empty_user_text():
    mock_llm = _MockLLM({})
    ctx = IntentContext()
    result = await classify_intent("", ctx, mock_llm)
    assert result is not None
    assert result.type == IntentType.KNOWLEDGE_QUERY


@pytest.mark.asyncio
async def test_classify_intent_bad_json():
    class _BadJsonLLM:
        async def chat_completion(self, **kwargs):
            return {"answer": "not json", "usage": {}}

    ctx = IntentContext()
    result = await classify_intent("test", ctx, _BadJsonLLM())
    assert result is None


# ── resolve_intent ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_resolve_intent_llm_none():
    ctx = IntentContext()
    result = await resolve_intent("任何问题", ctx, llm_service=None)
    assert result.type == IntentType.KNOWLEDGE_QUERY
    assert result.rag_query == "任何问题"


@pytest.mark.asyncio
async def test_resolve_intent_classify_success():
    mock_llm = _MockLLM({
        "intent_type": "data_query",
        "primary": "key_schedule",
        "slots": {},
        "rag_query": "",
        "reasoning": "日程查询",
    })
    ctx = IntentContext()
    result = await resolve_intent("什么时候报名", ctx, llm_service=mock_llm)
    assert result.type == IntentType.DATA_QUERY
    assert result.recognized[0].primary == "key_schedule"


@pytest.mark.asyncio
async def test_resolve_intent_classify_fail_fallback():
    ctx = IntentContext()
    result = await resolve_intent("test", ctx, llm_service=_FailLLM())
    assert result.type == IntentType.KNOWLEDGE_QUERY
    assert result.rag_query == "test"
