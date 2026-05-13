import pytest
from services.knowledge.service import KnowledgeService
from tests.eval.golden_set import GOLDEN_QUERIES


@pytest.mark.asyncio
async def test_golden_set_recall():
    svc = KnowledgeService()
    hits = 0
    for gq in GOLDEN_QUERIES:
        results, ctx = await svc.search_for_rag(query=gq.query, top_k=5)
        found_sections = set()
        for r in results:
            dt = r.metadata.get("document_title", "")
            st = r.metadata.get("section_title", "")
            found_sections.add((dt, st))

        expected = set(gq.expected_sections)
        if expected & found_sections:
            hits += 1

    recall = hits / len(GOLDEN_QUERIES)
    assert recall >= 0.75, f"Golden set recall@5 = {recall:.2f}, target >= 0.75"
