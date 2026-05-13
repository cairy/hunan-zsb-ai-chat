"""services.domain.zsb.messaging 纯函数单测（不依赖 services __init__ 全量导入）。"""

from types import SimpleNamespace

from services.domain.zsb.messaging import (
    format_enrollment_no_local_data,
    format_enrollment_success,
    format_exam_major_disambiguation,
    format_exam_new_intent_no_school,
    format_exam_pending_no_school,
    format_schedule_no_local_data,
    format_schedule_success,
    format_zydk_hits,
    format_zydk_platform_only,
    vocational_like_hint,
)


_PLATFORM_URL = "https://zsb.hneao.cn/ks/"
_HOWTO = "登录省专升本信息平台后，在相应栏目按院校、招生专业查询科目。"

# 不应在任何用户可见文案中出现的臆测/不确定语气词。
_SPECULATIVE_TOKENS = (
    "可能",
    "或许",
    "也许",
    "推测",
    "估计",
    "大概",
    "应该是",
    "似乎",
    "大约",
    "约莫",
    "貌似",
    "疑似",
)


def _assert_platform_block_separated(text: str) -> None:
    """`省专升本信息平台` 前必须是空行（\\n\\n），否则 markdown 渲染会把它合并进上一段。"""
    idx = text.find("省专升本信息平台")
    assert idx >= 0, f"未发现 platform 行: {text!r}"
    assert text[idx - 2 : idx] == "\n\n", (
        f"'省专升本信息平台' 前应为段落分隔 \\n\\n，"
        f"实际为 {text[max(0, idx - 3) : idx]!r}；完整文案：{text!r}"
    )


def _assert_no_speculation(text: str) -> None:
    for tok in _SPECULATIVE_TOKENS:
        assert tok not in text, f"文案中出现臆测词 {tok!r}: {text!r}"


# ----- 既有用例（保留） -----


def test_vocational_like_hint():
    assert vocational_like_hint("湖南交通职业学院 舞蹈学")
    assert not vocational_like_hint("深圳职业技术大学 某专业")
    assert not vocational_like_hint("")


def test_enrollment_vs_zydk_wording_distinct():
    e = format_enrollment_no_local_data("https://x/", "h1")
    z = format_zydk_platform_only("https://x/", "h2")
    assert "未在本地" in e or "本地" in e
    assert "专本" in z or "对照" in z
    assert e != z


def test_format_enrollment_success_contains_policy_and_rows():
    rows = [
        SimpleNamespace(university_code="10010", university_name="示例大学"),
        SimpleNamespace(university_code="10020", university_name="测试学院"),
    ]
    out = format_enrollment_success(
        rows,
        "https://zsb.hneao.cn/ks/",
        "按院校查看",
        policy_reference="《实施方案》附件1《招生高校名单》",
        data_as_of="2026-04-27 10:00:00",
    )
    assert "附件1" in out
    assert "10010 示例大学" in out
    assert "10020 测试学院" in out
    assert "数据同步时间" in out


# ----- platform block 段落分隔一致性 -----


def test_platform_separator_format_exam_pending_no_school():
    out = format_exam_pending_no_school("湖南中医药大学 中药学", _PLATFORM_URL, _HOWTO)
    _assert_platform_block_separated(out)


def test_platform_separator_format_exam_new_intent_no_school():
    out = format_exam_new_intent_no_school("湖南中医药大学 中药学", _PLATFORM_URL, _HOWTO)
    _assert_platform_block_separated(out)


def test_platform_separator_format_exam_major_disambiguation():
    candidates = [
        SimpleNamespace(
            enrollment_major="中药学（中药制药方向）", enrollment_major_code="100802"
        ),
        SimpleNamespace(
            enrollment_major="中药学（中药资源方向）", enrollment_major_code="100803"
        ),
    ]
    out = format_exam_major_disambiguation(
        "湖南中医药大学", candidates, _PLATFORM_URL, _HOWTO
    )
    _assert_platform_block_separated(out)


def test_platform_separator_format_schedule_success():
    out = format_schedule_success(
        ["- 报名：3 月", "- 考试：4 月"], _PLATFORM_URL, _HOWTO
    )
    _assert_platform_block_separated(out)


def test_platform_separator_format_schedule_no_local_data_no_dataset():
    out = format_schedule_no_local_data("no_dataset", _PLATFORM_URL, _HOWTO)
    _assert_platform_block_separated(out)


def test_platform_separator_format_schedule_no_local_data_no_rows():
    out = format_schedule_no_local_data("no_rows", _PLATFORM_URL, _HOWTO)
    _assert_platform_block_separated(out)


def test_platform_separator_format_enrollment_success():
    rows = [SimpleNamespace(university_code="10010", university_name="示例大学")]
    out = format_enrollment_success(
        rows,
        _PLATFORM_URL,
        _HOWTO,
        policy_reference="《实施方案》附件1",
        data_as_of="2026-04-27",
    )
    _assert_platform_block_separated(out)


def test_platform_separator_format_enrollment_no_local_data():
    out = format_enrollment_no_local_data(
        _PLATFORM_URL, _HOWTO, policy_reference="《实施方案》附件1"
    )
    _assert_platform_block_separated(out)


def test_platform_separator_format_zydk_platform_only():
    out = format_zydk_platform_only(_PLATFORM_URL, _HOWTO)
    _assert_platform_block_separated(out)


def test_platform_separator_format_zydk_hits():
    rows = [SimpleNamespace(zkzy="护理", bkzy="护理学")]
    out = format_zydk_hits(rows, "护理", _PLATFORM_URL, _HOWTO)
    _assert_platform_block_separated(out)


# ----- 无臆测语气词 -----


def test_no_speculation_format_exam_pending_no_school():
    out = format_exam_pending_no_school("湖南中医药大学 中药学", _PLATFORM_URL, _HOWTO)
    _assert_no_speculation(out)


def test_no_speculation_format_exam_new_intent_no_school():
    out = format_exam_new_intent_no_school("湖南中医药大学 中药学", _PLATFORM_URL, _HOWTO)
    _assert_no_speculation(out)


def test_no_speculation_format_exam_major_disambiguation():
    candidates = [
        SimpleNamespace(enrollment_major="中药学（A）", enrollment_major_code="100802"),
        SimpleNamespace(enrollment_major="中药学（B）", enrollment_major_code="100803"),
    ]
    out = format_exam_major_disambiguation(
        "湖南中医药大学", candidates, _PLATFORM_URL, _HOWTO
    )
    _assert_no_speculation(out)


def test_no_speculation_format_schedule_success():
    out = format_schedule_success(["- 报名：3 月"], _PLATFORM_URL, _HOWTO)
    _assert_no_speculation(out)


def test_no_speculation_format_schedule_no_local_data():
    out_a = format_schedule_no_local_data("no_dataset", _PLATFORM_URL, _HOWTO)
    out_b = format_schedule_no_local_data("no_rows", _PLATFORM_URL, _HOWTO)
    _assert_no_speculation(out_a)
    _assert_no_speculation(out_b)


def test_no_speculation_format_enrollment_success():
    rows = [SimpleNamespace(university_code="10010", university_name="示例大学")]
    out = format_enrollment_success(
        rows,
        _PLATFORM_URL,
        _HOWTO,
        policy_reference="《实施方案》附件1",
        data_as_of="2026-04-27",
    )
    _assert_no_speculation(out)


def test_no_speculation_format_enrollment_no_local_data():
    out = format_enrollment_no_local_data(
        _PLATFORM_URL, _HOWTO, policy_reference="《实施方案》附件1"
    )
    _assert_no_speculation(out)


def test_no_speculation_format_zydk_platform_only():
    out = format_zydk_platform_only(_PLATFORM_URL, _HOWTO)
    _assert_no_speculation(out)


def test_no_speculation_format_zydk_hits():
    rows = [SimpleNamespace(zkzy="护理", bkzy="护理学")]
    out = format_zydk_hits(rows, "护理", _PLATFORM_URL, _HOWTO)
    _assert_no_speculation(out)


# ----- 已删除的具体臆测短语 -----


def test_schedule_no_local_data_removed_specific_phrase():
    out = format_schedule_no_local_data("no_rows", _PLATFORM_URL, _HOWTO)
    assert "可能尚未从官方侧同步" not in out
