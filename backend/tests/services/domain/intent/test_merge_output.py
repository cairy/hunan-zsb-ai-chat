"""merge_output() 单元测试。"""

from __future__ import annotations

from services.domain.intent.merge_output import (
    _format_dispatch_results,
    _fallback_merge,
)


def test_format_dispatch_results_success():
    class MockDispatch:
        found: bool = True
        content: str = "湖南大学计算机考高数和英语"

    texts = _format_dispatch_results([MockDispatch()])
    assert "湖南大学" in texts[0]


def test_format_dispatch_results_not_found():
    class MockDispatch:
        found: bool = False

    texts = _format_dispatch_results([MockDispatch()])
    assert "未找到" in texts[0]


def test_fallback_merge_all_empty():
    result = _fallback_merge([], "")
    assert "未找到" in result


def test_fallback_merge_structured_only():
    result = _fallback_merge(["计算机考高数和英语"], "")
    assert "高数" in result


def test_fallback_merge_mixed():
    """部分结果未找到时，只保留有效结果。"""
    result = _fallback_merge(["计算机考高数和英语", "未找到相关信息"], "")
    assert "高数" in result
    assert "未找到" not in result
