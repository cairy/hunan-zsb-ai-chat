"""HYBRID 分支：查表结果与 RAG 直接整合（替代独立的 merge_output LLM）。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from services.core.types import (
    IntentContext,
    IntentResult,
    IntentType,
    QueryResult,
    RecognizedIntent,
)
from services.domain.chat.turn.intent_router import _handle_hybrid


def _setup_mock_retrieval_service(search_fn):
    """注入 mock RetrievalService 单例，供 _handle_hybrid 内部 get_retrieval_service() 使用。"""
    from services.core.rag.retrieval import set_retrieval_service

    mock_svc = MagicMock()
    mock_svc.search = search_fn
    set_retrieval_service(mock_svc)


@pytest.mark.asyncio
async def test_handle_hybrid_direct_llm_merge(monkeypatch: pytest.MonkeyPatch):
    calls: dict[str, int] = {"structured": 0, "retrieval": 0, "llm": 0}

    def fake_dispatch(recognized_list, db_session):
        calls["structured"] += 1
        return QueryResult(
            found=True,
            content="本地表：某校某专业",
        )

    class FakeHit:
        def __init__(self, content, metadata):
            self.content = content
            self.metadata = metadata

    async def fake_retrieval_search(*_a, **_kw):
        calls["retrieval"] += 1
        return [
            FakeHit("政策原文摘录一", {"document_title": "文档A"}),
            FakeHit("政策原文摘录二", {"document_title": "文档B"}),
        ], None

    async def fake_chat_completion(*_a, **_kw):
        calls["llm"] += 1
        return {
            "answer": "整合后的完整回答",
            "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
        }

    monkeypatch.setattr(
        "services.domain.structured.dispatcher.dispatch",
        fake_dispatch,
    )
    _setup_mock_retrieval_service(fake_retrieval_search)

    llm_service = MagicMock()
    llm_service.chat_completion = fake_chat_completion

    intent = IntentResult(
        type=IntentType.HYBRID,
        recognized=[
            RecognizedIntent(primary="zydk", slots={"zkzy_hint": "hint"}, confidence=0.9),
        ],
        rag_query="免试与加分政策",
        usage={"prompt_tokens": 5, "completion_tokens": 0, "total_tokens": 5},
    )
    ctx = IntentContext(history_summary="上一轮摘要", last_user_text="续问")
    out = await _handle_hybrid(intent, MagicMock(), "用户原文", ctx, llm_service=llm_service)

    assert calls["structured"] == 1
    assert calls["retrieval"] == 1
    assert calls["llm"] == 1
    assert out.handled is True
    assert out.use_rag is False
    assert out.answer == "整合后的完整回答"
    assert len(out.sources) >= 1
    assert out.intent_usage.get("total_tokens") == 3


@pytest.mark.asyncio
async def test_handle_hybrid_fallback_when_llm_fails(monkeypatch: pytest.MonkeyPatch):
    calls: dict[str, int] = {"structured": 0, "retrieval": 0}

    def fake_dispatch(recognized_list, db_session):
        calls["structured"] += 1
        return QueryResult(found=True, content="结构化结果")

    class FakeHit:
        def __init__(self, content, metadata):
            self.content = content
            self.metadata = metadata

    async def fake_retrieval_search(*_a, **_kw):
        calls["retrieval"] += 1
        return [FakeHit("RAG内容", {"document_title": "文档"})], None

    async def failing_chat_completion(*_a, **_kw):
        raise RuntimeError("LLM 失败")

    monkeypatch.setattr(
        "services.domain.structured.dispatcher.dispatch",
        fake_dispatch,
    )
    _setup_mock_retrieval_service(fake_retrieval_search)

    llm_service = MagicMock()
    llm_service.chat_completion = failing_chat_completion

    intent = IntentResult(
        type=IntentType.HYBRID,
        recognized=[
            RecognizedIntent(primary="key_schedule", slots={}, confidence=0.9),
        ],
        rag_query="报名时间",
    )
    ctx = IntentContext()
    out = await _handle_hybrid(intent, MagicMock(), "用户原文", ctx, llm_service=llm_service)

    assert out.handled is True
    assert "结构化结果" in out.answer
    assert "RAG内容" in out.answer
