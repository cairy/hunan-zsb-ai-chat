from services.core.document.markdown_preprocess import (
    strip_exam_subjects_index_preface,
    strip_yaml_frontmatter,
)


def test_strip_yaml_frontmatter():
    raw = '---\ntitle: "t"\nx: 1\n---\n\n# Hello\n\nBody.'
    assert strip_yaml_frontmatter(raw).startswith("# Hello")


def test_strip_yaml_empty_string():
    assert strip_yaml_frontmatter("") == ""


def test_strip_exam_subjects_index_preface_from_heading():
    raw = "# T\n\n## 院校目录\n\n1. x\n\n---\n\n## 全量科目一览表\n\n| a |"
    assert strip_exam_subjects_index_preface(raw).startswith("## 全量科目一览表")


def test_strip_exam_subjects_index_preface_from_table_head():
    raw = "前言\n| 院校代码 | 院校名称 | 招生专业代码 | 招生专业 | 考试科目 |\n| --- |"
    out = strip_exam_subjects_index_preface(raw)
    assert out.startswith("| 院校代码 |")


def test_strip_exam_subjects_noop_without_marker():
    assert strip_exam_subjects_index_preface("# 其它\n\n正文") == "# 其它\n\n正文"
