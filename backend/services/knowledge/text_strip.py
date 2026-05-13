"""Chunk 正文预处理：去掉 YAML front matter 与松散元数据行，把预算留给正文。"""

import re

_YAML_FRONT_MATTER = re.compile(r"^\ufeff?---\s*\r?\n[\s\S]*?\r?\n---\s*\r?\n")
_LOOSE_YAML_LINE = re.compile(
    r"^(title|generated_at|source_api|stage_count|lang|year)\s*[:：]",
    re.IGNORECASE,
)


def _strip_yaml_frontmatter(text: str) -> str:
    """去掉 chunk 开头的 YAML front matter，把预算留给正文与表格。"""
    if not text:
        return text
    s = text
    m = _YAML_FRONT_MATTER.match(s)
    if m:
        return s[m.end() :].lstrip()
    return s


def _strip_loose_yaml_lines(text: str) -> str:
    """部分 chunk 不以 --- 包裹，仍以逐行 key: 形式残留元数据，需去掉。"""
    if not text:
        return text
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if stripped == "---":
            i += 1
            continue
        if _LOOSE_YAML_LINE.match(stripped):
            i += 1
            continue
        break
    return "\n".join(lines[i:]).lstrip()
