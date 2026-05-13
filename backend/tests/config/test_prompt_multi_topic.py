from config.prompts import build_rag_system_prompt, _rag_static_section


def test_prompt_contains_multi_topic_instruction():
    _rag_static_section.cache_clear()
    prompt = build_rag_system_prompt("context", "免试生和退役士兵的报考资格")
    assert "多主题问题结构化" in prompt
    assert "当前摘录未提及" in prompt
