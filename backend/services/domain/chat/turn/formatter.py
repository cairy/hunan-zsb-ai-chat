"""结构化查表结果格式化为用户可见文本。"""

from __future__ import annotations

from typing import List

from services.core.types import QueryResult


def format_structured_results(results: List[QueryResult]) -> str:
    """多路查表结果换行拼接；全无正文时返回统一未找到话术。"""
    if not results:
        return "未找到相关信息"
    parts = []
    for r in results:
        if r.content:
            parts.append(r.content)
    return "\n\n".join(parts) if parts else "未找到相关信息"


__all__ = [
    "format_structured_results",
]
