"""ProviderFactory：本地存储、向量 local/cloud、嵌入 local。"""

from unittest.mock import patch

import pytest
from pydantic import ValidationError

from config.typed_settings import reset_settings_cache
from services.infra.factory import ProviderFactory


class _FakeChromaStore:
    """避免单测环境必须安装 chromadb。"""

    def __init__(self, persist_dir="", collection_name="", dimension=768):
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self.dimension = dimension
        self._ensure_ready_called = False

    async def ensure_ready(self):
        self._ensure_ready_called = True


def _stub_import_chroma_store():
    return _FakeChromaStore


@pytest.fixture(autouse=True)
def reset_factory():
    reset_settings_cache()
    yield
    reset_settings_cache()


def test_create_document_store_local():
    factory = ProviderFactory()
    store = factory.create_document_store()
    assert store is not None


def test_create_document_store_unknown_raises(monkeypatch):
    monkeypatch.setenv("STORAGE_PROVIDER", "cos")
    factory = ProviderFactory()
    with pytest.raises(ValidationError):
        factory.create_document_store()


def test_create_vector_store_local(monkeypatch):
    monkeypatch.setenv("VECTOR_PROVIDER", "local")
    factory = ProviderFactory()
    with patch('services.infra.factory._import_chroma_store', _stub_import_chroma_store):
        store = factory.create_vector_store()
        assert isinstance(store, _FakeChromaStore)


@pytest.mark.asyncio
async def test_ensure_vector_store_ready_local(monkeypatch):
    monkeypatch.setenv("VECTOR_PROVIDER", "local")
    factory = ProviderFactory()
    with patch('services.infra.factory._import_chroma_store', _stub_import_chroma_store):
        await factory.ensure_vector_store_ready()
        store = factory._vector_store
        assert isinstance(store, _FakeChromaStore)
        assert store._ensure_ready_called is True


def test_create_vector_store_cloud_missing_uri(monkeypatch):
    monkeypatch.setenv("VECTOR_PROVIDER", "cloud")
    # 显式置空，避免本机 ``backend/.env`` 里仍有 Milvus URI 时单测被污染。
    monkeypatch.setenv("VECTOR_MILVUS_URI", "")
    monkeypatch.setenv("VECTOR_MILVUS_TOKEN", "tok")
    factory = ProviderFactory()
    with pytest.raises(ValueError, match="VECTOR_MILVUS_URI"):
        factory.create_vector_store()


def test_create_embedding_provider_local():
    factory = ProviderFactory()
    prov = factory.create_embedding_provider()
    assert prov is not None
