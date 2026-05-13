"""
Embedding 服务抽象接口
定义统一的文本向量化操作，支持本地模型和API服务实现

注：``embed_single`` 在基类内置进程内 ``TTLCache``，命中相同 query 时直接复用向量，
避免对话场景下重复打 HTTP/本地推理。子类只需覆写 ``_embed_single_impl`` 即可享受缓存；
``embed`` 批量路径不入此缓存（不同 batch 形状下命中率低且易污染）。
"""

from abc import ABC, abstractmethod
from typing import List

from cachetools import TTLCache


# 单条 query 的进程内缓存：1024 条 / 1 小时 TTL，足以覆盖会话内重复改写
_QUERY_CACHE_MAXSIZE = 1024
_QUERY_CACHE_TTL_SECONDS = 3600


class EmbeddingProvider(ABC):
    """
    文本嵌入模型抽象接口
    支持文本的批量向量化
    """

    def __init__(self, dimension: int = 768):
        """
        初始化嵌入模型

        Args:
            dimension: 向量维度
        """
        self._dimension = dimension
        # 每个 provider 实例独享缓存：避免不同模型/维度的向量串扰
        self._query_cache: TTLCache[str, List[float]] = TTLCache(
            maxsize=_QUERY_CACHE_MAXSIZE, ttl=_QUERY_CACHE_TTL_SECONDS
        )

    @property
    def dimension(self) -> int:
        """返回向量维度"""
        return self._dimension

    @property
    def max_batch_size(self) -> int:
        """
        最大批处理大小
        子类可覆盖以限制批量大小
        """
        return 32

    @abstractmethod
    async def embed(self, texts: List[str]) -> List[List[float]]:
        """
        批量文本向量化

        Args:
            texts: 待向量化的文本列表

        Returns:
            向量列表，与输入文本一一对应

        Raises:
            ValueError: 文本为空或过长
            Exception: 模型调用失败
        """
        pass

    async def embed_single(self, text: str) -> List[float]:
        """
        单条文本向量化（带 TTL 缓存的便利方法）

        命中 ``_query_cache`` 时直接返回；miss 走 ``_embed_single_impl``，
        默认实现委托回 ``embed([text])``，子类可覆写以优化单条调用路径。
        """
        cached = self._query_cache.get(text)
        if cached is not None:
            return cached
        vec = await self._embed_single_impl(text)
        # 仅缓存非空向量，避免把临时失败固化为永久空回包
        if vec:
            self._query_cache[text] = vec
        return vec

    async def _embed_single_impl(self, text: str) -> List[float]:
        """
        单条向量化实际实现钩子。默认走批量接口；子类如有更高效的单条路径可覆写。
        """
        results = await self.embed([text])
        return results[0] if results else []

    def split_batch(self, texts: List[str]) -> List[List[str]]:
        """
        将大列表分割为适合批处理的小列表

        Args:
            texts: 文本列表

        Returns:
            分批后的列表
        """
        batch_size = self.max_batch_size
        return [texts[i : i + batch_size] for i in range(0, len(texts), batch_size)]
