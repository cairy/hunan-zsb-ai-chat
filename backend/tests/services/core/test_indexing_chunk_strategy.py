from services.core.rag.indexing import IndexingPipeline


def test_markdown_policy_doc_no_longer_forced_single_chunk():
    pipe = IndexingPipeline()
    text = "# 标题\n\n## 二、招生对象\n\n" + ("条款内容。" * 600)
    chunks = pipe._chunks_for_index(
        text,
        is_markdown=True,
        metadata={"document_id": "d1", "document_title": "湖南省2026年普通高等学校专升本考试招生工作实施方案"},
    )
    assert len(chunks) >= 2
    assert all("section_type" in (c.metadata or {}) for c in chunks)


def test_markdown_table_doc_tagged_as_table_window():
    pipe = IndexingPipeline()
    text = (
        "## 全量科目一览表\n\n"
        "| 院校代码 | 院校名称 | 招生专业代码 | 招生专业 | 考试科目 |\n"
        "| --- | --- | --- | --- | --- |\n"
        + "| 1001 | A大学 | 001 | 专业A | 英语+高数 |\n" * 80
    )
    chunks = pipe._chunks_for_index(
        text,
        is_markdown=True,
        metadata={"document_id": "d2", "document_title": "各招生专业考试科目"},
    )
    assert len(chunks) >= 1
    assert any((c.metadata or {}).get("section_type") == "table_window" for c in chunks)


class TestSectionAwareIndexing:
    def test_policy_doc_uses_section_chunker(self):
        pipe = IndexingPipeline()
        # 构造超过 2048 字符的 markdown 文本，触发 SectionAwareChunker
        body = "详细说明。" * 500
        text = f"# 标题\n\n## 一、章节\n\n{body}\n\n## 二、章节\n\n内容。"
        chunks = pipe._chunks_for_index(text, is_markdown=True, metadata={"document_title": "测试"})
        assert any(c.metadata.get("section_title") for c in chunks)

    def test_attachment_metadata_set(self):
        pipe = IndexingPipeline()
        body = "详细说明。" * 500
        text = f"## 一\n{body}"
        chunks = pipe._chunks_for_index(text, is_markdown=True, metadata={"document_title": "附件2.退役军人"})
        assert chunks[0].metadata.get("is_attachment") is True
        assert chunks[0].metadata.get("attachment_number") == "2"
