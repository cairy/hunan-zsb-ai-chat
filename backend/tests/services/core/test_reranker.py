"""CrossEncoderReranker 主路径回归：构建结果须使用 RerankedResult（曾误写 RerankerResult 导致 NameError）。"""

import pytest
from unittest.mock import patch

from services.core.rag.reranker import CrossEncoderReranker, RerankedResult
from services.infra.vector.base import SearchResult


@pytest.mark.asyncio
async def test_cross_encoder_rerank_builds_reranked_result_after_batch_scores():
    results = [
        SearchResult(
            chunk_id="c1",
            document_id="d1",
            content="专升本政策说明",
            score=0.5,
            metadata={},
        ),
        SearchResult(
            chunk_id="c2",
            document_id="d2",
            content="考试科目安排",
            score=0.4,
            metadata={},
        ),
    ]
    reranker = CrossEncoderReranker()
    with patch.object(reranker, "_init_model", return_value=None), patch.object(
        reranker, "_compute_scores", return_value=[0.9, 0.3]
    ):
        out = await reranker.rerank("专升本", results)
    assert len(out) == 2
    assert all(isinstance(x, RerankedResult) for x in out)
    assert out[0].rerank_score >= out[1].rerank_score  # sorted desc
