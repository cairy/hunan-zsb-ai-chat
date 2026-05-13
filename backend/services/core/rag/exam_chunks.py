"""考试科目文档切块合并：表窗口截取与重复标题去重（检索与后处理共用单实现）。"""

from __future__ import annotations

from typing import List, Optional

from services.infra.vector.base import SearchResult

_EXAM_SUBJECTS_DOC_MERGE_MAX_CHARS = 1400


def _dedupe_exam_subject_repeat_section_headers(text: str) -> str:
    """
    同一向量块或相邻块内可能重复「## 全量科目一览表」及表头行（切块重叠），去掉第 2 段起的重复标题块。
    """
    marker = "## 全量科目一览表"
    if not text or marker not in text:
        return text
    parts = text.split(marker)
    if len(parts) <= 2:
        return text
    rebuilt = parts[0] + marker + parts[1]
    for extra in parts[2:]:
        s = extra.lstrip()
        lines = s.splitlines()
        k = 0
        if lines and "| 院校代码 |" in lines[0] and "院校名称" in lines[0]:
            k = 1
            if len(lines) > 1 and "---" in lines[1]:
                k = 2
        rebuilt += "\n" + "\n".join(lines[k:])
    return rebuilt


def _strip_leading_duplicate_exam_banner(text: str) -> str:
    """后续 chunk 常以重复二级标题 + 表头行起笔，拼接前去掉。"""
    lines = text.splitlines()
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i >= len(lines) or lines[i].strip() != "## 全量科目一览表":
        return text
    i += 1
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines) and "| 院校代码 |" in lines[i] and "院校名称" in lines[i]:
        i += 1
        if i < len(lines) and "---" in lines[i]:
            i += 1
        return "\n".join(lines[i:]).lstrip()
    return text


def _trim_exam_subjects_merged_for_prompt(merged: str, max_chars: int) -> str:
    """合并同文档多 chunk 后，从「全量科目一览表」或表头起截断，避免预算被目录/元数据占满。"""
    if not merged:
        return merged
    start = -1
    for m in (
        "## 全量科目一览表",
        "| 院校代码 | 院校名称 | 招生专业代码 | 招生专业 | 考试科目 |",
        "| 院校代码 | 院校名称 |",
    ):
        i = merged.find(m)
        if i >= 0 and (start < 0 or i < start):
            start = i
    if start > 0:
        merged = merged[start:].lstrip()
    if len(merged) > max_chars:
        return merged[: max_chars - 12].rstrip() + "\n\n…（已截断）"
    return merged


def _exam_subjects_table_window_from_chunks(parts: List[SearchResult], max_chars: int) -> str:
    """从含表头的首个 chunk 起顺序拼接后续块，避免 `join(全文件)` 导致重叠/重复与上下文爆炸。"""
    if not parts or max_chars < 200:
        return ""
    rows: List[tuple] = []
    for p in parts:
        meta = p.metadata or {}
        try:
            cidx = int(meta.get("chunk_index", 0))
        except (TypeError, ValueError):
            cidx = 0
        rows.append((cidx, p.content or ""))
    rows.sort(key=lambda x: x[0])

    markers = (
        "## 全量科目一览表",
        "| 院校代码 | 院校名称 | 招生专业代码 | 招生专业 | 考试科目 |",
    )
    start_i: Optional[int] = None
    slice_from = 0
    for i, (_, text) in enumerate(rows):
        pos = -1
        for m in markers:
            j = text.find(m)
            if j >= 0 and (pos < 0 or j < pos):
                pos = j
        if pos >= 0:
            start_i = i
            slice_from = pos
            break

    if start_i is None:
        merged = "\n\n".join(t for _, t in rows if t)
        merged = _dedupe_exam_subject_repeat_section_headers(merged)
        return _trim_exam_subjects_merged_for_prompt(merged, max_chars)

    out: List[str] = []
    total = 0
    for i in range(start_i, len(rows)):
        t = rows[i][1]
        if i == start_i:
            t = t[slice_from:].lstrip()
        else:
            t = _strip_leading_duplicate_exam_banner(t)
        t = t.strip()
        if not t:
            continue
        sep = 2 if out else 0
        room = max_chars - total - sep
        if room <= 0:
            break
        if len(t) <= room:
            out.append(t)
            total += len(t) + sep
        else:
            out.append(t[: max(0, room - 1)].rstrip() + "…")
            total = max_chars
            break

    merged = "\n\n".join(out)
    merged = _dedupe_exam_subject_repeat_section_headers(merged)
    if len(merged) > max_chars:
        return merged[: max_chars - 12].rstrip() + "\n\n…（已截断）"
    return merged
