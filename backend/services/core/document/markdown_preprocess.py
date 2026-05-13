"""
Markdown 索引前预处理：去掉 front matter，避免首块全是元数据、表格落在后续块难以命中。
"""

import re

_YAML_BLOCK = re.compile(r"^\ufeff?---\s*\r?\n[\s\S]*?\r?\n---\s*\r?\n")
# 《各招生专业考试科目》自动生成 md：表前有说明块、「院校目录」等，与检索目标（表内行）语义弱相关
_EXAM_SUBJECTS_TABLE_HEAD = "| 院校代码 | 院校名称 | 招生专业代码 | 招生专业 | 考试科目 |"


def strip_yaml_frontmatter(text: str) -> str:
    """移除标准 --- ... --- YAML 头。"""
    if not text:
        return text
    m = _YAML_BLOCK.match(text)
    if m:
        return text[m.end() :].lstrip()
    return text


def strip_exam_subjects_index_preface(text: str) -> str:
    """若为正文体裁的「全量科目一览表」文档，索引/embed 仅从表头或该二级标题起算，不嵌入说明/院校目录段。

    不影响不含这些标记的普通 Markdown；YAML 需已先由 strip_yaml_frontmatter 去掉。
    """
    if not text:
        return text
    for marker in ("## 全量科目一览表", _EXAM_SUBJECTS_TABLE_HEAD):
        i = text.find(marker)
        if i != -1:
            return text[i:].lstrip()
    return text
