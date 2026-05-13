"""
回答后处理：移除不应暴露给用户的内部引用话术。
"""

from __future__ import annotations

import re

# 命中示例：
# - （参考文档[1]）
# - 参考文档[2]
# - 根据参考文档[3]，
_REMOVE_PATTERNS = (
    re.compile(r"[（(]\s*参考文档\s*\[\d+\]\s*[）)]"),
    re.compile(r"参考文档\s*\[\d+\]"),
    re.compile(r"(根据|依据)\s*参考文档(?:\s*\[\d+\])?[，,:：]?\s*"),
)


def sanitize_answer_text(text: str, *, trim_edges: bool = True) -> str:
    """清理回答中的内部引用标记，避免输出「参考文档[1]」类文案。"""
    if not text:
        return text

    cleaned = text
    for pattern in _REMOVE_PATTERNS:
        cleaned = pattern.sub("", cleaned)

    # 清理替换后的轻微标点噪声（如「，，」）
    cleaned = re.sub(r"([，。；：,.!?！？])\1+", r"\1", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip() if trim_edges else cleaned


class StreamingAnswerSanitizer:
    """
    流式文本清理器：
    - 每次 push 原始 chunk
    - 仅输出「可安全落地」的前缀，尾部保留一定长度防止跨 chunk 匹配漏网
    """

    def __init__(self, holdback_chars: int = 64):
        self._holdback_chars = max(16, holdback_chars)
        self._pending = ""
        self._full_raw = ""
        self._emitted_non_ws = False

    def push(self, chunk: str) -> str:
        if not chunk:
            return ""

        self._full_raw += chunk
        self._pending += chunk
        if len(self._pending) <= self._holdback_chars:
            return ""

        emit_raw = self._pending[:-self._holdback_chars]
        self._pending = self._pending[-self._holdback_chars :]
        # 流式分片不裁剪首尾空白，避免把有效换行吞掉
        cleaned = sanitize_answer_text(emit_raw, trim_edges=False)
        if cleaned and cleaned.strip():
            self._emitted_non_ws = True
        return cleaned

    def flush(self) -> str:
        tail_raw = self._pending
        tail = sanitize_answer_text(tail_raw, trim_edges=False) if tail_raw else ""
        # 兜底：若整段流式输出被清洗器意外吞空，则回退原始文本，避免前端完全收不到回答
        if not self._emitted_non_ws and not (tail and tail.strip()):
            if self._full_raw.strip():
                tail = self._full_raw
                self._emitted_non_ws = True
        elif tail and tail.strip():
            self._emitted_non_ws = True

        self._pending = ""
        self._full_raw = ""
        return tail
