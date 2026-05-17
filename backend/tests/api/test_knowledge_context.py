from unittest.mock import MagicMock, patch

from services.core.rag.retrieval import RetrievalResult
from services.knowledge.service import KnowledgeService


class TestBuildContextGrouping:
    def test_groups_by_section_and_merges(self):
        with patch("services.knowledge.service.get_retrieval_service") as mock_get:
            mock_get.return_value = MagicMock()
            svc = KnowledgeService()
            results = [
                RetrievalResult(
                    chunk_id="c1", document_id="d1", content="第一部分内容。",
                    score=0.5, rank=1,
                    metadata={"document_title": "主方案", "section_title": "三、免试", "paragraph_index": 0},
                ),
                RetrievalResult(
                    chunk_id="c2", document_id="d1", content="第二部分内容。",
                    score=0.4, rank=2,
                    metadata={"document_title": "主方案", "section_title": "三、免试", "paragraph_index": 1},
                ),
            ]
            ctx = svc.build_context(results, max_length=2000, query="免试资格")
            # 合并后只剩 1 个 block，两个部分内容都在其中
            assert ctx.count("[1]") == 1
            assert ctx.count("[2]") == 0
            assert "第一部分内容" in ctx
            assert "第二部分内容" in ctx
