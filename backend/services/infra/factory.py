"""
Provider 工厂：根据配置创建各类 Provider 实例。

生命周期由应用 lifespan 显式管理：
- 启动时 ``create_provider_factory()`` 创建并初始化
- 关闭时 ``factory.close_all()`` 释放资源
- 运行期通过 ``get_default_factory()`` 获取当前实例（测试可替换）。
"""

from __future__ import annotations

from typing import Optional

from config.typed_settings import get_settings


def _import_local_storage():
    from services.infra.storage.local import LocalDocumentStore
    return LocalDocumentStore


def _import_chroma_store():
    from services.infra.vector.chroma import ChromaStore
    return ChromaStore


def _import_milvus_store():
    from services.infra.vector.milvus import MilvusVectorStore
    return MilvusVectorStore


def _import_local_embedding():
    from services.core.embedding.local import LocalEmbedding
    return LocalEmbedding


def _import_dashscope_embedding():
    from services.core.embedding.dashscope import DashScopeEmbedding
    return DashScopeEmbedding


class ProviderFactory:
    """Provider 工厂：根据配置创建对应 Provider 实例，实例级缓存。"""

    def __init__(self):
        self._document_store: Optional[object] = None
        self._vector_store: Optional[object] = None
        self._embedding_provider: Optional[object] = None

    def create_document_store(self):
        """创建文档存储 Provider（仅本地目录）。"""
        if self._document_store is not None:
            return self._document_store

        settings = get_settings()
        provider_type = settings.storage_provider

        if provider_type == 'local':
            LocalDocumentStore = _import_local_storage()
            base_path = settings.local_storage_path
            self._document_store = LocalDocumentStore(base_path=base_path)
        elif provider_type == 'minio':
            raise NotImplementedError("MinIOStore 尚未实现，请先使用 local 模式")
        else:
            raise ValueError(f"未知的存储 Provider 类型: {provider_type}（仅支持 local）")

        return self._document_store

    def create_vector_store(self, dimension: Optional[int] = None):
        """
        创建向量存储 Provider

        VECTOR_PROVIDER=local：Chroma；cloud：Milvus（pymilvus）。
        ``dimension`` 缺省时与当前 ``EMBEDDING_*`` 输出维一致（``get_settings().embedding_output_dimension()``）。
        """
        if self._vector_store is not None:
            return self._vector_store

        settings = get_settings()
        if dimension is None:
            dimension = settings.embedding_output_dimension()
        provider_type = settings.vector_provider

        if provider_type == 'local':
            ChromaStore = _import_chroma_store()
            persist_dir = settings.vector_chroma_persist_dir
            collection_name = settings.vector_collection_name
            self._vector_store = ChromaStore(
                persist_dir=persist_dir,
                collection_name=collection_name,
                dimension=dimension,
            )
        elif provider_type == 'cloud':
            MilvusVectorStore = _import_milvus_store()
            uri = settings.vector_milvus_uri
            token = settings.vector_milvus_token
            database = settings.vector_database_name
            collection = settings.vector_collection_name
            if not uri:
                raise ValueError("VECTOR_PROVIDER=cloud 需要配置 VECTOR_MILVUS_URI")
            if not token:
                raise ValueError("VECTOR_PROVIDER=cloud 需要配置 VECTOR_MILVUS_TOKEN")
            self._vector_store = MilvusVectorStore(
                uri=uri,
                token=token,
                database_name=database,
                collection_name=collection,
                dimension=dimension,
            )
        else:
            raise ValueError(f"未知的向量存储类型: {provider_type}（仅支持 local / cloud）")

        return self._vector_store

    async def ensure_vector_store_ready(self) -> None:
        """
        创建并初始化向量库：同一配置下幂等，供启动时显式完成目录/连接/Collection 等就绪。
        """
        store = self.create_vector_store()
        await store.ensure_ready()

    def create_embedding_provider(self):
        """创建 Embedding Provider。"""
        if self._embedding_provider is not None:
            return self._embedding_provider

        settings = get_settings()
        provider_type = settings.embedding_provider

        if provider_type == 'local':
            LocalEmbedding = _import_local_embedding()
            model_name = settings.embedding_model
            local_files_only = settings.embedding_offline
            self._embedding_provider = LocalEmbedding(
                model_name=model_name,
                local_files_only=local_files_only,
            )
        elif provider_type == 'dashscope':
            DashScopeEmbedding = _import_dashscope_embedding()
            dim = settings.embedding_output_dimension()
            self._embedding_provider = DashScopeEmbedding(
                api_key=settings.embedding_api_key,
                base_url=settings.embedding_base_url,
                model=settings.embedding_model,
                dimension=dim,
                timeout=settings.embedding_timeout,
            )
        elif provider_type == 'ollama':
            raise NotImplementedError("OllamaEmbedding 尚未实现，请先使用 local 或 dashscope 模式")
        elif provider_type == 'openai':
            raise NotImplementedError("OpenAIEmbedding 尚未实现，请先使用 local 或 dashscope 模式")
        else:
            raise ValueError(
                f"未知的 Embedding Provider 类型: {provider_type}（支持 local / dashscope / openai / ollama 预留）"
            )

        return self._embedding_provider

    def reset_cache(self):
        """重置工厂缓存（测试或重载配置时使用）。"""
        self._document_store = None
        self._vector_store = None
        self._embedding_provider = None

    async def close_all(self):
        """关闭向量库连接等资源。"""
        if self._vector_store is not None:
            await self._vector_store.close()
            self._vector_store = None
        self._document_store = None
        self._embedding_provider = None


# 模块级默认实例：由应用 lifespan 显式创建与销毁。
_default_factory: Optional[ProviderFactory] = None


def get_default_factory() -> ProviderFactory:
    """返回当前默认工厂实例；未设置时自动创建（兼容旧调用方）。"""
    global _default_factory
    if _default_factory is None:
        _default_factory = ProviderFactory()
    return _default_factory


def set_default_factory(factory: Optional[ProviderFactory]) -> None:
    """设置默认工厂实例；传入 ``None`` 表示清除。"""
    global _default_factory
    _default_factory = factory
