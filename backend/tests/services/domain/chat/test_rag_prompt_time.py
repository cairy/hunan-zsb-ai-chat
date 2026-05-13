"""日程/时间节点类 RAG：注入 RAG_TIME_INTENT_BLOCK，与 build_rag_system_prompt 配合。"""

from config.prompts import RAG_TIME_INTENT_BLOCK, build_rag_system_prompt


def test_time_intent_injects_block():
    out = build_rag_system_prompt(
        "日程摘录",
        "湖南省专升本各阶段时间什么时候",
        time_intent=True,
    )
    assert RAG_TIME_INTENT_BLOCK.strip()[:20] in out
    assert "有据必答" in out


def test_time_intent_default_off():
    out = build_rag_system_prompt("x", "湖南省专升本各阶段时间", time_intent=False)
    assert "日程与时间节点" not in out
