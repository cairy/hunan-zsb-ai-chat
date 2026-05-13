"""DashScope 嵌入：批大小与返回顺序。"""

import asyncio
from unittest.mock import AsyncMock, MagicMock


from config.typed_settings import reset_settings_cache
from services.core.embedding.dashscope import DashScopeEmbedding
from services.infra.factory import ProviderFactory, set_default_factory


def _make_embedding_response(n: int, dim: int):
    resp = MagicMock()
    resp.data = []
    for i in range(n):
        item = MagicMock()
        item.index = i
        item.embedding = [float((i + 1) * 0.01 + j * 0.001) for j in range(dim)]
        resp.data.append(item)
    return resp


def test_dashscope_embed_empty():
    e = DashScopeEmbedding(
        api_key="k",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        model="text-embedding-v4",
        dimension=4,
    )
    assert asyncio.run(e.embed([])) == []


def test_dashscope_embed_single_batch():
    e = DashScopeEmbedding(
        api_key="k",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        model="text-embedding-v4",
        dimension=2,
    )
    mock = AsyncMock(return_value=_make_embedding_response(2, 2))
    e._client.embeddings.create = mock
    out = asyncio.run(e.embed(["a", "b"]))
    assert len(out) == 2
    assert len(out[0]) == 2
    mock.assert_called_once()


def test_dashscope_embed_over_10_batches():
    e = DashScopeEmbedding(
        api_key="k",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        model="text-embedding-v4",
        dimension=3,
    )
    call_count = 0

    async def side_effect(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        inp = kwargs.get("input", [])
        n = len(inp) if isinstance(inp, list) else 1
        return _make_embedding_response(n, 3)

    e._client.embeddings.create = AsyncMock(side_effect=side_effect)
    texts = [f"x{i}" for i in range(12)]
    out = asyncio.run(e.embed(texts))
    assert len(out) == 12
    assert call_count == 2


def test_create_embedding_provider_dashscope(monkeypatch, request):
    """工厂读 ``get_settings()``；用 ``EMBEDDING_DIMENSIONS`` + ``reset_settings_cache`` 固定输出维。"""
    reset_settings_cache()
    request.addfinalizer(reset_settings_cache)
    set_default_factory(ProviderFactory())
    monkeypatch.setenv("EMBEDDING_PROVIDER", "dashscope")
    monkeypatch.setenv("EMBEDDING_API_KEY", "test-key")
    monkeypatch.setenv(
        "EMBEDDING_BASE_URL",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    )
    monkeypatch.setenv("EMBEDDING_MODEL", "text-embedding-v4")
    monkeypatch.setenv("EMBEDDING_TIMEOUT", "30")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "128")
    reset_settings_cache()

    prov = ProviderFactory().create_embedding_provider()
    assert isinstance(prov, DashScopeEmbedding)
    assert prov.dimension == 128
