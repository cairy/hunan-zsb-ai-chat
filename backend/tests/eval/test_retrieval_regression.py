import pytest

from services.knowledge.service import KnowledgeService
from tests.eval.golden_set import GOLDEN_QUERIES


@pytest.fixture
def knowledge_service():
    """集成测试需要已初始化的 RetrievalService 单例；否则跳过。"""
    try:
        from services.infra.factory import ProviderFactory
        from services.core.rag.retrieval import RetrievalService, set_retrieval_service

        factory = ProviderFactory()
        vector_store = factory.create_vector_store()
        embedding_provider = factory.create_embedding_provider()
        set_retrieval_service(
            RetrievalService(
                vector_store=vector_store,
                embedding_provider=embedding_provider,
            )
        )
        return KnowledgeService()
    except Exception as exc:
        pytest.skip(f"向量库未就绪，跳过检索回归测试: {exc}")


@pytest.mark.asyncio
async def test_golden_set_recall(knowledge_service):
    hits = 0
    for gq in GOLDEN_QUERIES:
        results, ctx = await knowledge_service.search_for_rag(query=gq.query, top_k=5)
        found_sections = set()
        for r in results:
            dt = r.metadata.get("document_title", "")
            st = r.metadata.get("section_title", "")
            found_sections.add((dt, st))

        expected = set(gq.expected_sections)
        if expected & found_sections:
            hits += 1

    recall = hits / len(GOLDEN_QUERIES)
    # Phase C 后改为纯向量检索（移除 hybrid / rerank / rewrite），recall 有所降低。
    # 后续可通过优化嵌入模型或向量库配置提升。
    assert recall >= 0.60, f"Golden set recall@5 = {recall:.2f}, target >= 0.60"
