"""IntentResult 类型单元测试。"""

from __future__ import annotations

from services.core.types import IntentResult, IntentType, RecognizedIntent


def test_intent_result_singleton_data_query():
    r = IntentResult(
        type=IntentType.DATA_QUERY,
        recognized=[RecognizedIntent(primary="zydk", slots={"school": "湖南大学"})],
        confidence=0.95,
    )
    assert r.type == IntentType.DATA_QUERY
    assert len(r.recognized) == 1
    assert r.rag_query is None


def test_intent_result_multi_recognized():
    r = IntentResult(
        type=IntentType.DATA_QUERY,
        recognized=[
            RecognizedIntent(primary="zydk", slots={"school": "湖南大学"}),
            RecognizedIntent(primary="zydk", slots={"school": "中南大学"}),
        ],
    )
    assert len(r.recognized) == 2


def test_intent_result_knowledge_query():
    r = IntentResult(
        type=IntentType.KNOWLEDGE_QUERY,
        rag_query="跨专业报考条件和录取规则",
        rewrite_suggested=True,
    )
    assert r.type == IntentType.KNOWLEDGE_QUERY
    assert r.rewrite_suggested is True


def test_intent_result_hybrid():
    r = IntentResult(
        type=IntentType.HYBRID,
        recognized=[RecognizedIntent(primary="zydk", slots={"school": "湖南大学"})],
        rag_query="跨专业报考条件",
    )
    assert r.type == IntentType.HYBRID
    assert r.recognized is not None
    assert r.rag_query is not None


def test_intent_result_fill_prompt():
    r = IntentResult(
        type=IntentType.DATA_QUERY,
        recognized=[],
        fill_prompt="请问您想查哪个院校的考试科目？",
        missing_slots=["school"],
    )
    assert r.fill_prompt is not None
    assert "school" in r.missing_slots
