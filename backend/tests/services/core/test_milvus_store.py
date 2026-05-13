"""MilvusVectorStore 契约与分支（mock，不连 Zilliz）。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

_BM25_FIELD = "bm25_sparse"


def test_search_bm25_returns_empty_when_bm25_not_supported():
    from services.infra.vector.milvus import MilvusVectorStore

    store = MilvusVectorStore(
        uri="https://example.zillizcloud.com",
        token="t",
        database_name="default",
        collection_name="c",
        dimension=768,
    )
    store._has_function_bm25 = False
    out = asyncio.run(store.search_bm25("query", top_k=3))
    assert out == []


@pytest.mark.asyncio
async def test_milvus_search_raises_on_collection_failure(monkeypatch):
    """连接/查询底层异常应转为 VectorStoreError 上抛，区别于'查无结果'。"""
    from services.infra.vector.base import VectorStoreError
    from services.infra.vector.milvus import MilvusVectorStore

    store = MilvusVectorStore(
        uri="https://example.zillizcloud.com",
        token="t",
        database_name="default",
        collection_name="c",
        dimension=4,
    )

    def _raise(*_args, **_kw):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(store, "_collection_sync", _raise)
    with pytest.raises(VectorStoreError):
        await store.search([0.0, 0.0, 0.0, 0.0], top_k=3)


@pytest.mark.asyncio
async def test_milvus_upsert_raises_on_failure(monkeypatch):
    from services.infra.vector.base import VectorStoreError
    from services.infra.vector.milvus import MilvusVectorStore
    from services.infra.vector.types import KnowledgeChunk

    store = MilvusVectorStore(
        uri="https://example.zillizcloud.com",
        token="t",
        database_name="default",
        collection_name="c",
        dimension=4,
    )

    def _raise(*_args, **_kw):
        raise RuntimeError("write quota exceeded")

    monkeypatch.setattr(store, "_collection_sync", _raise)
    chunk = KnowledgeChunk(
        chunk_id="c1",
        document_id="d1",
        content="hello",
        vector=[0.0, 0.0, 0.0, 0.0],
        chunk_index=0,
        start_position=0,
        end_position=5,
        metadata={},
    )
    with pytest.raises(VectorStoreError):
        await store.upsert([chunk])


@pytest.mark.asyncio
async def test_milvus_health_check_raises_on_failure(monkeypatch):
    from services.infra.vector.base import VectorStoreError
    from services.infra.vector.milvus import MilvusVectorStore

    store = MilvusVectorStore(
        uri="https://example.zillizcloud.com",
        token="t",
        database_name="default",
        collection_name="c",
        dimension=4,
    )

    def _raise(*_args, **_kw):
        raise RuntimeError("auth failed")

    monkeypatch.setattr(store, "_ensure_connection_sync", _raise)
    with pytest.raises(VectorStoreError):
        await store.health_check()


@pytest.mark.asyncio
async def test_search_bm25_skips_pymilvus_when_not_supported():
    """无 Function BM25 时不得进入 _search_bm25_sync / col.search(bm25)。"""
    from services.infra.vector.milvus import MilvusVectorStore

    store = MilvusVectorStore(
        uri="https://example.zillizcloud.com",
        token="t",
        database_name="default",
        collection_name="c",
        dimension=768,
    )
    store._has_function_bm25 = False
    with patch.object(
        MilvusVectorStore, "_search_bm25_sync", side_effect=AssertionError
    ):
        r = await store.search_bm25("q", 2)
    assert r == []


def test_detect_function_bm25_sparsity_field():
    pytest.importorskip("pymilvus")
    from pymilvus import DataType

    from services.infra.vector.milvus import MilvusVectorStore

    good = SimpleNamespace(
        schema=SimpleNamespace(
            fields=[
                SimpleNamespace(name="other", dtype=DataType.FLOAT_VECTOR),
                SimpleNamespace(
                    name=_BM25_FIELD, dtype=DataType.SPARSE_FLOAT_VECTOR
                ),
            ]
        )
    )
    assert MilvusVectorStore._detect_function_bm25(good) is True

    no_sparse = SimpleNamespace(
        schema=SimpleNamespace(
            fields=[
                SimpleNamespace(name="embedding", dtype=DataType.FLOAT_VECTOR),
            ]
        )
    )
    assert MilvusVectorStore._detect_function_bm25(no_sparse) is False


@pytest.mark.asyncio
async def test_search_uses_embedding_anns_field():
    from services.infra.vector.milvus import MilvusVectorStore

    store = MilvusVectorStore(
        uri="https://example.zillizcloud.com",
        token="t",
        database_name="default",
        collection_name="c",
        dimension=4,
    )
    col = MagicMock()

    def fake_search(*_a, **kwargs):
        assert kwargs.get("anns_field") == "embedding"
        h = SimpleNamespace(
            id="c1",
            distance=0.1,
            entity={"document_id": "d1", "content": "x", "meta_json": ""},
        )
        return [[h]]

    col.search.side_effect = fake_search
    with patch.object(store, "_collection_sync", return_value=col):
        hits = await store.search([0.1, 0.2, 0.3, 0.4], top_k=2)
    assert len(hits) == 1
    assert hits[0].chunk_id == "c1"
    assert col.search.call_count == 1


@pytest.mark.asyncio
async def test_search_bm25_uses_sparse_anns_field():
    pytest.importorskip("pymilvus")
    from services.infra.vector.milvus import MilvusVectorStore

    store = MilvusVectorStore(
        uri="https://example.zillizcloud.com",
        token="t",
        database_name="default",
        collection_name="c",
        dimension=4,
    )
    store._has_function_bm25 = True
    col = MagicMock()

    def bm25_search(*_a, **kwargs):
        assert kwargs.get("anns_field") == _BM25_FIELD
        h = SimpleNamespace(
            id="b1",
            distance=0.2,
            entity={"document_id": "d1", "content": "x", "meta_json": ""},
        )
        return [[h]]

    col.search.side_effect = bm25_search
    with patch.object(store, "_collection_sync", return_value=col):
        out = await store.search_bm25("keyword", top_k=1)
    assert len(out) == 1
    assert out[0].chunk_id == "b1"


def test_supports_bm25_reflects_flag():
    from services.infra.vector.milvus import MilvusVectorStore

    store = MilvusVectorStore(
        uri="https://example.zillizcloud.com",
        token="t",
        database_name="default",
        collection_name="c",
        dimension=768,
    )
    store._has_function_bm25 = False
    assert store.supports_bm25() is False
    store._has_function_bm25 = True
    assert store.supports_bm25() is True


def test_nondefault_db_skips_bootstrap_when_target_db_connects():
    """有库可连时先返回，不依赖 list/describe 权限，也不应误调 create_database。"""
    pytest.importorskip("pymilvus")
    from services.infra.vector.milvus import MilvusVectorStore

    create = MagicMock()
    store = MilvusVectorStore(
        uri="https://example.zillizcloud.com",
        token="t",
        database_name="Free-01",
        collection_name="c",
        dimension=4,
    )
    with (
        patch.object(
            MilvusVectorStore, "_probe_target_database_reachable", return_value=True
        ),
        patch("pymilvus.db.create_database", create),
    ):
        store._maybe_create_nondefault_database()
    create.assert_not_called()
