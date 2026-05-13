from services.core.rag.retrieval import RetrievalService, RetrievalResult


def _mk_result(score: float) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=f"c_{score}",
        document_id="d1",
        content="x",
        score=score,
        rank=0,
        metadata={},
    )


def test_hybrid_threshold_uses_relative_and_fallback_topn():
    svc = RetrievalService()
    results = [_mk_result(0.01), _mk_result(0.006), _mk_result(0.004), _mk_result(0.002)]
    filtered, threshold, mode, reason = svc._apply_adaptive_threshold(
        results, retrieval_mode="hybrid"
    )
    assert mode == "hybrid_relative"
    assert threshold >= 0
    assert len(filtered) >= svc.hybrid_min_results
    assert "fallback_top" in reason


def test_dense_threshold_keeps_absolute_semantics():
    svc = RetrievalService()
    results = [_mk_result(0.62), _mk_result(0.54), _mk_result(0.41)]
    filtered, threshold, mode, _reason = svc._apply_adaptive_threshold(
        results, retrieval_mode="vector"
    )
    assert mode == "dense_absolute"
    assert threshold <= svc.dense_score_threshold
    assert all(r.score >= svc.dense_min_score_floor for r in filtered)
