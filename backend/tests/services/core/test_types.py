from services.core.types import (
    IntentType,
    IntentResult,
    IntentContext,
    RecognizedIntent,
    QueryResult,
)


def test_intent_result_needs_fill():
    r = IntentResult(type=IntentType.DATA_QUERY, fill_prompt="请问...")
    assert r.needs_fill is True


def test_intent_result_no_fill():
    r = IntentResult(type=IntentType.KNOWLEDGE_QUERY, rag_query="政策是什么")
    assert r.needs_fill is False


def test_recognized_intent_roundtrip():
    s = RecognizedIntent(primary="exam_subjects", slots={"school": "湖大变"}, confidence=0.9)
    d = s.to_dict()
    s2 = RecognizedIntent.from_dict(d)
    assert s2.primary == s.primary
    assert s2.slots == s.slots
    assert s2.confidence == s.confidence


def test_recognized_intent_from_dict_invalid():
    assert RecognizedIntent.from_dict(None) is None
    assert RecognizedIntent.from_dict({}) is None


def test_intent_context_to_dict():
    c = IntentContext(history_summary="用户查询考试科目", last_user_text="湖南大学考试科目")
    d = c.to_dict()
    assert d["history_summary"] == "用户查询考试科目"
    assert d["last_user_text"] == "湖南大学考试科目"


def test_intent_context_with_last_intent():
    last = RecognizedIntent(primary="exam_subjects", slots={"school": "湖大"})
    c = IntentContext(history_summary="...", last_intent=last, last_user_text="上一轮")
    d = c.to_dict()
    assert d["last_intent"]["primary"] == "exam_subjects"


def test_intent_context_from_dict():
    d = {
        "history_summary": "用户查过",
        "last_user_text": "湖南大学考试",
        "last_intent": {"primary": "exam_subjects", "slots": {}, "confidence": 0.8},
    }
    c = IntentContext.from_dict(d)
    assert c.history_summary == "用户查过"
    assert c.last_user_text == "湖南大学考试"
    assert c.last_intent is not None
    assert c.last_intent.primary == "exam_subjects"


def test_intent_context_from_dict_invalid():
    assert IntentContext.from_dict(None).history_summary == ""
    assert IntentContext.from_dict({}).history_summary == ""
    assert IntentContext.from_dict("not a dict").history_summary == ""


def test_intent_result_to_dict():
    r = IntentResult(
        type=IntentType.KNOWLEDGE_QUERY,
        rag_query="政策是什么",
        confidence=0.95,
        usage={"prompt_tokens": 10},
    )
    d = r.to_dict()
    assert d["type"] == "knowledge_query"
    assert d["rag_query"] == "政策是什么"
    assert d["confidence"] == 0.95
    assert d["usage"]["prompt_tokens"] == 10


def test_query_result_to_dict():
    q = QueryResult(
        found=True, content="考试科目", sources=[{"title": "test"}], source_meta={"year": 2025}
    )
    d = q.to_dict()
    assert d["found"] is True
    assert d["content"] == "考试科目"
    assert d["sources"][0]["title"] == "test"
    assert d["source_meta"]["year"] == 2025


def test_query_result():
    q = QueryResult(found=True, content="考试科目：高等数学", sources=[{"title": "test"}])
    assert q.found is True
    assert "高等数学" in q.content


def test_recognized_intent_round_trip():
    from services.core.types import RecognizedIntent

    original = RecognizedIntent(
        primary="zydk",
        slots={"school": "湖南涉外经济学院"},
        confidence=0.95,
        raw_model_usage={"prompt_tokens": 100},
    )
    d = original.to_dict()
    assert d["primary"] == "zydk"
    assert d["slots"]["school"] == "湖南涉外经济学院"
    assert d["confidence"] == 0.95

    restored = RecognizedIntent.from_dict(d)
    assert restored.primary == "zydk"
    assert restored.slots == {"school": "湖南涉外经济学院"}
    assert restored.confidence == 0.95
