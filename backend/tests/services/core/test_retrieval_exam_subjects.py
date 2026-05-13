"""考试科目文档合并：表前 junk 块拉取同文档全量后应从表头截取。"""

from services.infra.vector.base import SearchResult

from services.core.rag.exam_chunks import (
    _dedupe_exam_subject_repeat_section_headers,
    _exam_subjects_table_window_from_chunks,
    _trim_exam_subjects_merged_for_prompt,
)


def test_trim_prefers_full_subject_table_heading():
    junk = "# t\n## 院校目录\n\nx\n\n"
    table = "## 全量科目一览表\n\n| 院校代码 | 考试科目 |\n| --- | --- |\n| 1 | 大学英语 |"
    merged = junk + table
    out = _trim_exam_subjects_merged_for_prompt(merged, 5000)
    assert "院校目录" not in out
    assert "全量科目一览表" in out
    assert "大学英语" in out


def test_trim_truncates_long_block():
    table = "## 全量科目一览表\n\n" + ("x\n" * 5000)
    out = _trim_exam_subjects_merged_for_prompt(table, 80)
    assert len(out) <= 90
    assert "已截断" in out


def _sr(idx: int, content: str) -> SearchResult:
    return SearchResult(
        chunk_id=f"c{idx}",
        document_id="doc1",
        content=content,
        score=1.0,
        metadata={"chunk_index": idx},
    )


def test_dedupe_removes_repeat_heading_inside_one_blob():
    a = "## 全量科目一览表\n| 院校代码 | 院校名称 | 招生专业代码 | 招生专业 | 考试科目 |\n| --- | --- | --- | --- | --- |\n| 1 | x | y | z | 大学英语 |"
    b = (
        "\n\n## 全量科目一览表\n| 院校代码 | 院校名称 | 招生专业代码 | 招生专业 | 考试科目 |\n"
        "| --- | --- | --- | --- | --- |\n| 2 | a | b | c | 高等数学 |"
    )
    out = _dedupe_exam_subject_repeat_section_headers(a + b)
    assert out.count("## 全量科目一览表") == 1
    assert "大学英语" in out and "高等数学" in out


def test_table_window_starts_at_first_marker_chunk_not_full_concat():
    """含重叠切分时，从首个带「全量科目一览表」的块起拼，避免重复整表。"""
    junk = _sr(0, "# x\n## 院校目录\n\n1. a\n")
    table_0 = _sr(
        1,
        "## 全量科目一览表\n| 院校代码 | 考试科目 |\n| 1 | 大学英语 |",
    )
    table_1 = _sr(2, "| 2 | 高等数学 |")
    out = _exam_subjects_table_window_from_chunks([junk, table_0, table_1], 5000)
    assert "院校目录" not in out
    assert "全量科目一览表" in out
    assert "大学英语" in out
