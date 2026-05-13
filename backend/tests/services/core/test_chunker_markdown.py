"""
TextChunker：Markdown ATX 标题、长段前缀与纯文本回归
"""

from services.core.document.chunker import TextChunker


def test_markdown_merges_atx_heading_with_following_paragraph():
    c = TextChunker(chunk_size=800, chunk_overlap=50, min_chunk_size=10)
    text = "# 标题\n\n正文第一段。"
    out_md = c.chunk(text, is_markdown=True)
    out_plain = c.chunk(text, is_markdown=False)

    assert len(out_md) >= 1
    assert "# 标题\n正文第一段。" in out_md[0].content
    assert "\n\n# 标题\n" not in out_md[0].content
    # 非 Markdown：两段以空行拼接，标题不与下文合并为一行
    assert "# 标题\n\n正文第一段" in out_plain[0].content


def test_markdown_long_section_repeats_heading_prefix():
    c = TextChunker(chunk_size=120, chunk_overlap=20, min_chunk_size=15)
    body = "字" * 400
    text = f"# 章节名\n{body}"
    chunks = c.chunk(text, is_markdown=True)
    assert len(chunks) >= 2
    for ch in chunks:
        assert ch.content.startswith("# 章节名")


def test_chinese_numbered_heading_merge_unchanged_for_plain_mode():
    """非 Markdown 模式下仍合并「一、」类小标题（与既有行为一致）。"""
    c = TextChunker(chunk_size=800, chunk_overlap=50, min_chunk_size=10)
    text = "一、总则\n\n本条说明内容。"
    chunks = c.chunk(text, is_markdown=False)
    assert len(chunks) == 1
    assert "一、总则" in chunks[0].content
    assert "本条说明" in chunks[0].content


def test_is_markdown_false_does_not_treat_atx_as_heading():
    c = TextChunker(chunk_size=800, chunk_overlap=50, min_chunk_size=10)
    text = "## 小节\n\n仅一行。"
    chunks = c.chunk(text, is_markdown=False)
    assert len(chunks) == 1
    assert "## 小节\n\n仅一行。" in chunks[0].content


class TestSectionAwareChunker:
    def test_whole_section_under_1200(self):
        text = "## 一、招生对象\n\n符合条件即可报名。\n\n## 二、招生计划\n\n分普通计划和免试计划。"
        from services.core.document.chunker import SectionAwareChunker
        chunker = SectionAwareChunker()
        chunks = chunker.chunk(text, is_markdown=True)
        assert len(chunks) == 2
        assert "一、招生对象" in chunks[0].content
        assert "二、招生计划" in chunks[1].content

    def test_section_exceeds_1200_gets_split_with_prefix(self):
        body = "详细说明。" * 350  # ~1750 字，超过 hard_cap 1600
        text = f"## 三、测试章节\n\n{body}"
        from services.core.document.chunker import SectionAwareChunker
        chunker = SectionAwareChunker()
        chunks = chunker.chunk(text, is_markdown=True)
        assert len(chunks) >= 2
        for c in chunks:
            assert "三、测试章节" in c.content

    def test_hard_cap_1600(self):
        body = "句。" * 900  # ~1800 字
        text = f"## 四、超长\n\n{body}"
        from services.core.document.chunker import SectionAwareChunker
        chunker = SectionAwareChunker()
        chunks = chunker.chunk(text, is_markdown=True)
        for c in chunks:
            assert len(c.content) <= 1600

    def test_short_fragment_merged(self):
        body = "句。" * 800  # ~1600 字
        text = f"## 五、边界\n\n{body}\n末尾几个字。"
        from services.core.document.chunker import SectionAwareChunker
        chunker = SectionAwareChunker()
        chunks = chunker.chunk(text, is_markdown=True)
        assert all(len(c.content) > 100 for c in chunks)
