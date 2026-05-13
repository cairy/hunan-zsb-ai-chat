import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from services.core.rag.search_pipeline import run_search_pipeline
from services.core.rag.types import SearchContext


class TestRunSearchPipelineMultiQuery:
    @pytest.mark.asyncio
    @patch("services.core.rag.search_pipeline.search_hybrid")
    async def test_multi_query_disabled_uses_single_path(self, mock_search_hybrid):
        mock_search_hybrid.return_value = []
        service = MagicMock()
        service.query_rewrite_enabled = False
        service.hybrid_enabled = True
        service.rerank_enabled = False
        service.diversity_enabled = False
        service.query_expander = AsyncMock()
        service.query_expander.expand.return_value = MagicMock(sub_queries=["q"], strategy="identity")
        service._apply_adaptive_threshold = lambda r, **kw: (r, 0.0, "", "")
        service.result_filter_service = AsyncMock()
        service.result_filter_service.apply = AsyncMock(return_value=[])
        service.search_context_cls = SearchContext
        service._log_search_diagnostics = lambda **kw: None

        _results = await run_search_pipeline(
            service, query="q", top_k=3, filters=None,
            apply_threshold=False, use_hybrid=True, use_rerank=False,
            use_diversity=False, use_query_rewrite=False,
            diversity_lambda=None, return_context=False,
        )
        assert _results == []
        mock_search_hybrid.assert_awaited_once()

    @pytest.mark.asyncio
    @patch("services.core.rag.search_pipeline.search_hybrid")
    async def test_multi_query_expands_and_searches(self, mock_search_hybrid):
        mock_search_hybrid.return_value = []
        service = MagicMock()
        service.query_rewrite_enabled = False
        service.hybrid_enabled = True
        service.rerank_enabled = False
        service.diversity_enabled = False
        service.query_expander = AsyncMock()
        service.query_expander.expand.return_value = MagicMock(
            sub_queries=["q", "q1", "q2"], strategy="llm"
        )
        service._apply_adaptive_threshold = lambda r, **kw: (r, 0.0, "", "")
        service.result_filter_service = AsyncMock()
        service.result_filter_service.apply = AsyncMock(return_value=[])
        service.search_context_cls = SearchContext
        service._log_search_diagnostics = lambda **kw: None
        # mock hybrid_service.rrf_fusion.fuse_multiple
        service.hybrid_service.rrf_fusion.fuse_multiple.return_value = []

        await run_search_pipeline(
            service, query="q", top_k=3, filters=None,
            apply_threshold=False, use_hybrid=True, use_rerank=False,
            use_diversity=False, use_query_rewrite=False,
            diversity_lambda=None, return_context=False,
        )
        assert mock_search_hybrid.await_count == 3
