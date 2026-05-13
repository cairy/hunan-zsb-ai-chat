"""资格类 RAG：注入分轨与「三等功」禁绑条，与 knowledge_service 截取逻辑配套。"""

from config.prompts import RAG_ELIGIBILITY_INTENT_BLOCK, build_rag_system_prompt


def test_eligibility_intent_injects_block():
    out = build_rag_system_prompt("摘录", "湖南省统招专升本报名条件有哪些", eligibility_intent=True)
    assert RAG_ELIGIBILITY_INTENT_BLOCK.strip()[:20] in out
    assert "三等功" in out


def test_eligibility_off_for_exam_subjects_question():
    q = "各招生专业考试科目是什么"
    out = build_rag_system_prompt("x", q, exam_subjects_intent=True, eligibility_intent=False)
    assert "资格与专项" not in out
