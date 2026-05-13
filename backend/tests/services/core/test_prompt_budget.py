"""prompt_budget：估算与裁剪。"""
from services.core.postprocess.prompt_budget import estimate_prompt_tokens, trim_for_prompt_budget


def test_trim_drops_old_messages_first():
    long_sys = "S" * 8000
    msgs = [
        {"role": "user", "content": "旧问"},
        {"role": "assistant", "content": "旧答"},
        {"role": "user", "content": "当前"},
    ]
    sp, kept = trim_for_prompt_budget(
        long_sys,
        msgs,
        max_prompt_tokens=200,
        completion_reserve_tokens=50,
        chars_per_token=2.0,
        message_overhead=2.0,
    )
    assert len(kept) < len(msgs) or len(sp) < len(long_sys)
    assert kept[-1]["content"] == "当前"


def test_estimate_grows_with_text():
    a = estimate_prompt_tokens("", [{"role": "user", "content": "hi"}])
    b = estimate_prompt_tokens("x" * 200, [{"role": "user", "content": "hi"}])
    assert b > a


def test_trim_preserves_rag_reference_suffix():
    """RAG 系统提示中【参考文档】在段末时，不得用「保留前 82% 字符」把摘录裁没。"""
    head = "规则" * 2500
    ref = "【参考文档】\n| 阶段 | 时间 |\n| 报名 | 3月1日 |\n"
    tail = "【用户问题】\n湖南省专升本日程\n"
    sys = head + ref + tail
    sp, _ = trim_for_prompt_budget(
        sys,
        [{"role": "user", "content": "问"}],
        max_prompt_tokens=500,
        completion_reserve_tokens=0,
        chars_per_token=2.0,
        message_overhead=1.0,
        system_floor_chars=50,
    )
    assert "【参考文档】" in sp
    assert "3月1日" in sp
    assert "湖南省专升本日程" in sp
