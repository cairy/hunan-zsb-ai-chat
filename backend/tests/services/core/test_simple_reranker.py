import pytest
from services.core.rag.reranker import SimpleReranker
from services.infra.vector.base import SearchResult


class TestSimpleRerankerEnhanced:
    @pytest.fixture
    def reranker(self):
        return SimpleReranker()

    @pytest.mark.asyncio
    async def test_section_title_bonus(self, reranker):
        results = [
            SearchResult(chunk_id="c1", document_id="d1", content="正文内容。", score=0.5, metadata={"section_title": "免试计划报名", "document_title": "主方案"}),
            SearchResult(chunk_id="c2", document_id="d1", content="正文内容。", score=0.5, metadata={"section_title": "普通计划", "document_title": "主方案"}),
        ]
        ranked = await reranker.rerank("免试", results)
        # 确保不是因为平局保持原顺序才通过
        assert ranked[0].chunk_id == "c1"
        assert ranked[0].rerank_score > ranked[1].rerank_score

    @pytest.mark.asyncio
    async def test_attachment_bonus(self, reranker):
        results = [
            SearchResult(chunk_id="c1", document_id="d1", content="正文内容。", score=0.5, metadata={"document_title": "附件2.退役军人", "section_title": ""}),
            SearchResult(chunk_id="c2", document_id="d1", content="正文内容。", score=0.5, metadata={"document_title": "主方案", "section_title": ""}),
        ]
        ranked = await reranker.rerank("附件2要求", results)
        assert ranked[0].chunk_id == "c1"
        assert ranked[0].rerank_score > ranked[1].rerank_score
