from services.core.postprocess.answer_postprocess import (
    StreamingAnswerSanitizer,
    sanitize_answer_text,
)
from config.prompts import build_rag_system_prompt


def test_sanitize_answer_text_removes_internal_reference_tag():
    raw = "根据2026年湖南省专升本关键日程安排（参考文档[1]），各阶段时间如下。"
    out = sanitize_answer_text(raw)
    assert "参考文档[1]" not in out
    assert "根据2026年湖南省专升本关键日程安排" in out


def test_streaming_sanitizer_handles_cross_chunk_reference():
    sanitizer = StreamingAnswerSanitizer(holdback_chars=32)
    c1 = sanitizer.push("根据2026年安排（参考文")
    c2 = sanitizer.push("档[1]），报名时间如下")
    c3 = sanitizer.flush()
    merged = c1 + c2 + c3
    assert "参考文档[1]" not in merged
    assert "报名时间如下" in merged


def test_rag_system_prompt_contains_no_internal_ref_output_rule():
    out = build_rag_system_prompt("摘录正文", "关键日程是什么")
    assert "输出文案去内部标号" in out
    assert "不要出现「参考文档[1]」" in out


def test_streaming_sanitizer_fallback_prevents_empty_answer():
    sanitizer = StreamingAnswerSanitizer(holdback_chars=16)
    # 模拟被规则整体清洗掉的场景
    _ = sanitizer.push("根据参考文档[1]")
    _ = sanitizer.push("，")
    tail = sanitizer.flush()
    assert tail != ""


def test_streaming_sanitizer_keeps_newlines_between_chunks():
    sanitizer = StreamingAnswerSanitizer(holdback_chars=8)
    out = []
    out.append(sanitizer.push("第一行\n"))
    out.append(sanitizer.push("第二行\n"))
    out.append(sanitizer.flush())
    merged = "".join(out)
    assert "第一行\n第二行" in merged
