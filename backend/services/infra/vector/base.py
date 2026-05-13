"""
向量存储抽象接口
定义统一的向量检索操作，支持 Chroma、Milvus 等实现
"""

import asyncio
import math
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List, Optional, TypeVar
from dataclasses import dataclass

from services.infra.vector.types import KnowledgeChunk


class VectorStoreError(RuntimeError):
    """向量存储底层故障（连接/查询/序列化等）。

    与"查无结果"严格区分：调用方拿到空列表说明库里确实没有匹配，
    拿到本异常说明底层不可用，应当上报或显式降级，不能静默当无结果。
    """


_T = TypeVar("_T")


async def run_blocking(func: Callable[..., _T], *args: Any, **kwargs: Any) -> _T:
    """统一封装阻塞操作到默认线程池，避免各实现重复 `loop.run_in_executor` 样板。"""
    loop = asyncio.get_running_loop()
    if kwargs:
        return await loop.run_in_executor(None, lambda: func(*args, **kwargs))
    return await loop.run_in_executor(None, func, *args)


def normalize_cosine_distance(distance: Any) -> float:
    """COSINE distance → [0, 1] 相似度。

    Milvus/Chroma 都返回 distance（越小越相似），统一用 ``1 - dist`` 并 clamp 到 [0,1]。
    数值异常一律按最差相似度（0）处理，避免 NaN/Inf 污染下游打分。
    """
    try:
        d = float(distance)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(d) or math.isinf(d):
        return 0.0
    return max(0.0, min(1.0, 1.0 - d))


def normalize_bm25_score(raw: Any) -> float:
    """BM25 原始分压到 [0, 1]，便于与稠密分在混合检索里尺度接近。"""
    try:
        d = float(raw)
    except (TypeError, ValueError):
        d = 0.0
    if d < 0:
        d = 0.0
    if d > 0 and d <= 1.0:
        return d
    return 1.0 / (1.0 + math.exp(-d / 5.0))


@dataclass
class SearchResult:
    """搜索结果"""
    chunk_id: str
    document_id: str
    content: str
    score: float
    metadata: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            'chunk_id': self.chunk_id,
            'document_id': self.document_id,
            'content': self.content,
            'score': self.score,
            'metadata': self.metadata
        }


class VectorStore(ABC):
    """
    向量存储抽象接口
    支持向量数据的插入、更新、检索和删除
    """

    def __init__(self, dimension: int = 768):
        """
        初始化向量存储

        Args:
            dimension: 向量维度（默认768，适配BGE模型）
        """
        self._dimension = dimension

    @property
    def dimension(self) -> int:
        """返回向量维度"""
        return self._dimension

    async def ensure_ready(self) -> None:
        """
        在首次对外服务前确保持久化目录、连接与业务 Collection 等就绪。
        默认无操作；各实现可覆写。应幂等、可安全多次调用。
        """
        return None

    @abstractmethod
    async def upsert(self, chunks: List[KnowledgeChunk]) -> bool:
        """
        批量插入或更新向量

        Args:
            chunks: 知识块列表

        Returns:
            是否操作成功
        """
        pass

    @abstractmethod
    async def search(
        self,
        query_vector: List[float],
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[SearchResult]:
        """
        向量相似度检索

        Args:
            query_vector: 查询向量
            top_k: 返回结果数量
            filters: 过滤条件

        Returns:
            搜索结果列表，按相似度降序
        """
        pass

    @abstractmethod
    async def delete_by_document(self, document_id: str) -> bool:
        """
        按文档ID删除所有相关向量

        Args:
            document_id: 文档ID

        Returns:
            是否删除成功
        """
        pass

    @abstractmethod
    async def delete_by_chunk_ids(self, chunk_ids: List[str]) -> bool:
        """
        按知识块ID删除

        Args:
            chunk_ids: 知识块ID列表

        Returns:
            是否删除成功
        """
        pass

    async def list_chunks_by_document(self, document_id: str) -> List[SearchResult]:
        """
        按文档列出全部向量块（用于多块合并补全文档上下文）。
        未实现的存储返回空列表。
        """
        return []

    @abstractmethod
    async def get_by_chunk_id(self, chunk_id: str) -> Optional[KnowledgeChunk]:
        """
        按ID获取知识块

        Args:
            chunk_id: 知识块ID

        Returns:
            知识块，不存在则返回None
        """
        pass

    @abstractmethod
    async def get_vectors_by_chunk_ids(self, chunk_ids: List[str]) -> Dict[str, List[float]]:
        """
        批量获取 chunk 向量，返回 ``{chunk_id: embedding}``。
        """
        pass

    @abstractmethod
    async def count(self, filters: Optional[Dict[str, Any]] = None) -> int:
        """
        统计向量数量

        Args:
            filters: 过滤条件

        Returns:
            数量
        """
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """
        健康检查

        Returns:
            是否健康
        """
        pass

    @abstractmethod
    async def close(self):
        """关闭连接，释放资源"""
        pass

    @abstractmethod
    async def reset_collection(self) -> None:
        """
        删除当前知识集合并按当前 schema 重建空集合（用于结构升级后全量重索引前）。
        会清空所有向量；调用方应同步将业务侧文档标记为待重建索引。
        """
        pass

    def supports_bm25(self) -> bool:
        """
        是否具备可用的 BM25/全文检索能力。
        云端 Milvus 在未接入 Zilliz Function BM25 前为 False；Chroma 在未启用进程内 BM25 时为 False。
        """
        return True

    @abstractmethod
    async def search_bm25(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[SearchResult]:
        """
        BM25关键词检索
        用于混合检索中的关键词匹配

        Args:
            query: 查询文本
            top_k: 返回结果数量
            filters: 过滤条件

        Returns:
            BM25搜索结果列表
        """
        pass
