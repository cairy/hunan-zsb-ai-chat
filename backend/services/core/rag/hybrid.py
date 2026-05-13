"""
混合检索：稠密向量路与稀疏 BM25 路各自打分排序，再由 RRF（Reciprocal Rank Fusion）合并为
单一候选列表供重排/阈值等下游使用。

边界：Chroma 路径下 BM25 多为进程内倒排；Milvus 路径下稀疏检索由向量库侧能力承担；具体
``VECTOR_PROVIDER`` 与参数见配置与 ``RetrievalService`` / ``search_pipeline``，本模块
只负责「两路结果 → 融合列表」算法与数据结构。

RRF（排名倒数和）用于融合：向量分数与 BM25 分数量纲不同，直接相加会偏袒某一侧；对各自
排名做 ``1/(k+rank)`` 求和更稳，且对长尾命中更友好。
"""

import logging
import time
from typing import Any, Dict, List, MutableMapping, Optional
from dataclasses import dataclass, field
from collections import defaultdict

from services.infra.vector.base import VectorStore, SearchResult, VectorStoreError

logger = logging.getLogger("retrieval.pipeline")


@dataclass
class FusedResult:
    """融合后的检索结果"""

    chunk_id: str
    document_id: str
    content: str
    score: float  # RRF融合分数
    vector_score: float = 0.0  # 向量检索分数
    bm25_score: float = 0.0  # BM25检索分数
    vector_rank: int = 0  # 向量检索排名
    bm25_rank: int = 0  # BM25检索排名
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "content": self.content,
            "score": self.score,
            "vector_score": self.vector_score,
            "bm25_score": self.bm25_score,
            "vector_rank": self.vector_rank,
            "bm25_rank": self.bm25_rank,
            "metadata": self.metadata,
        }


class ReciprocalRankFusion:
    """
    RRF (Reciprocal Rank Fusion) 算法实现
    用于融合多个检索结果列表

    RRF公式: score = Σ 1/(k + rank_i)
    其中 k 是常数（默认60），rank_i 是结果在第i个列表中的排名
    """

    def __init__(self, k: int = 60):
        """
        初始化RRF融合器

        Args:
            k: RRF常数，控制低排名结果的贡献度（默认60）
               较小的k会使高排名结果更重要
        """
        self.k = k

    def fuse(
        self,
        vector_results: List[SearchResult],
        bm25_results: List[SearchResult],
        vector_weight: float = 1.0,
        bm25_weight: float = 1.0,
    ) -> List[FusedResult]:
        """
        融合向量检索和BM25检索结果

        Args:
            vector_results: 向量检索结果
            bm25_results: BM25检索结果
            vector_weight: 向量检索权重（默认1.0）
            bm25_weight: BM25检索权重（默认1.0）

        Returns:
            融合后的结果列表，按RRF分数降序排列
        """
        # 收集所有文档ID
        all_chunk_ids = set()
        for r in vector_results:
            all_chunk_ids.add(r.chunk_id)
        for r in bm25_results:
            all_chunk_ids.add(r.chunk_id)

        # 构建chunk_id到metadata的映射（优先使用向量检索的metadata）
        metadata_map = {}
        for r in vector_results:
            metadata_map[r.chunk_id] = r.metadata
        for r in bm25_results:
            if r.chunk_id not in metadata_map:
                metadata_map[r.chunk_id] = r.metadata

        # 构建内容映射
        content_map = {}
        for r in vector_results:
            content_map[r.chunk_id] = r.content
        for r in bm25_results:
            if r.chunk_id not in content_map:
                content_map[r.chunk_id] = r.content

        # 构建文档ID映射
        doc_id_map = {}
        for r in vector_results:
            doc_id_map[r.chunk_id] = r.document_id
        for r in bm25_results:
            if r.chunk_id not in doc_id_map:
                doc_id_map[r.chunk_id] = r.document_id

        # 计算RRF分数
        fused_scores = defaultdict(
            lambda: {
                "vector_score": 0.0,
                "bm25_score": 0.0,
                "vector_rank": 0,
                "bm25_rank": 0,
                "rrf_score": 0.0,
            }
        )

        # 处理向量检索结果
        for rank, result in enumerate(vector_results, start=1):
            chunk_id = result.chunk_id
            # RRF分数: 1/(k + rank)
            rrf_score = vector_weight / (self.k + rank)
            fused_scores[chunk_id]["vector_score"] = result.score
            fused_scores[chunk_id]["vector_rank"] = rank
            fused_scores[chunk_id]["rrf_score"] += rrf_score

        # 处理BM25检索结果
        for rank, result in enumerate(bm25_results, start=1):
            chunk_id = result.chunk_id
            # RRF分数: 1/(k + rank)
            rrf_score = bm25_weight / (self.k + rank)
            fused_scores[chunk_id]["bm25_score"] = result.score
            fused_scores[chunk_id]["bm25_rank"] = rank
            fused_scores[chunk_id]["rrf_score"] += rrf_score

        # 构建融合结果列表
        fused_results = []
        for chunk_id in all_chunk_ids:
            scores = fused_scores[chunk_id]
            fused_results.append(
                FusedResult(
                    chunk_id=chunk_id,
                    document_id=doc_id_map.get(chunk_id, ""),
                    content=content_map.get(chunk_id, ""),
                    score=scores["rrf_score"],
                    vector_score=scores["vector_score"],
                    bm25_score=scores["bm25_score"],
                    vector_rank=scores["vector_rank"],
                    bm25_rank=scores["bm25_rank"],
                    metadata=metadata_map.get(chunk_id, {}),
                )
            )

        # 按RRF分数降序排列
        fused_results.sort(key=lambda x: x.score, reverse=True)

        return fused_results

    def fuse_multiple(
        self, result_lists: List[List[SearchResult]], weights: Optional[List[float]] = None
    ) -> List[FusedResult]:
        """
        融合多个检索结果列表

        Args:
            result_lists: 多个检索结果列表
            weights: 每个列表的权重（默认等权重）

        Returns:
            融合后的结果列表
        """
        if not result_lists:
            return []

        if weights is None:
            weights = [1.0] * len(result_lists)

        # 收集所有文档ID
        all_chunk_ids = set()
        for results in result_lists:
            for r in results:
                all_chunk_ids.add(r.chunk_id)

        # 构建元数据映射
        metadata_map = {}
        content_map = {}
        doc_id_map = {}
        for results in result_lists:
            for r in results:
                if r.chunk_id not in metadata_map:
                    metadata_map[r.chunk_id] = r.metadata
                if r.chunk_id not in content_map:
                    content_map[r.chunk_id] = r.content
                if r.chunk_id not in doc_id_map:
                    doc_id_map[r.chunk_id] = r.document_id

        # 计算RRF分数
        fused_scores = defaultdict(lambda: {"rrf_score": 0.0, "scores": [0.0] * len(result_lists)})

        for list_idx, (results, weight) in enumerate(zip(result_lists, weights)):
            for rank, result in enumerate(results, start=1):
                chunk_id = result.chunk_id
                rrf_score = weight / (self.k + rank)
                fused_scores[chunk_id]["rrf_score"] += rrf_score
                fused_scores[chunk_id]["scores"][list_idx] = result.score

        # 构建融合结果
        fused_results = []
        for chunk_id in all_chunk_ids:
            scores = fused_scores[chunk_id]
            fused_results.append(
                FusedResult(
                    chunk_id=chunk_id,
                    document_id=doc_id_map.get(chunk_id, ""),
                    content=content_map.get(chunk_id, ""),
                    score=scores["rrf_score"],
                    vector_score=scores["scores"][0] if len(scores["scores"]) > 0 else 0.0,
                    bm25_score=scores["scores"][1] if len(scores["scores"]) > 1 else 0.0,
                    metadata=metadata_map.get(chunk_id, {}),
                )
            )

        # 按RRF分数降序排列
        fused_results.sort(key=lambda x: x.score, reverse=True)

        return fused_results


class HybridRetrievalService:
    """
    混合检索服务
    整合向量检索和BM25关键词检索
    """

    def __init__(
        self,
        vector_store: Optional[VectorStore] = None,
        rrf_k: int = 60,
        vector_weight: float = 1.0,
        bm25_weight: float = 1.0,
    ):
        """
        初始化混合检索服务

        Args:
            vector_store: 向量存储（默认从工厂获取）
            rrf_k: RRF融合常数
            vector_weight: 向量检索权重
            bm25_weight: BM25检索权重
        """
        self._vector_store = vector_store
        self.rrf_fusion = ReciprocalRankFusion(k=rrf_k)
        self.vector_weight = vector_weight
        self.bm25_weight = bm25_weight

    @property
    def vector_store(self) -> VectorStore:
        """获取向量存储（延迟初始化）"""
        if self._vector_store is None:
            from services.infra.factory import get_default_factory

            self._vector_store = get_default_factory().create_vector_store()
        return self._vector_store

    async def search(
        self,
        query: str,
        query_vector: Optional[List[float]] = None,
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
        use_vector: bool = True,
        use_bm25: bool = True,
        stage_timings: Optional[MutableMapping[str, int]] = None,
    ) -> List[FusedResult]:
        """
        执行混合检索

        Args:
            query: 查询文本（用于BM25）
            query_vector: 查询向量（用于向量检索，可选）
            top_k: 返回结果数量
            filters: 过滤条件
            use_vector: 是否使用向量检索
            use_bm25: 是否使用BM25检索
            stage_timings: 若传入，写入 ``hybrid_*_ms`` 子阶段耗时（毫秒），供 ``DEBUG`` 下
                ``retrieval.pipeline`` 单行日志使用。

        Returns:
            融合后的检索结果
        """
        vector_results: List[SearchResult] = []
        bm25_results: List[SearchResult] = []

        def _elapsed_ms(start: float) -> int:
            return int((time.perf_counter() - start) * 1000)

        # 向量检索
        if use_vector:
            try:
                if query_vector is None:
                    t_embed = time.perf_counter()
                    from services.infra.factory import get_default_factory

                    embedding_provider = get_default_factory().create_embedding_provider()
                    query_vector = await embedding_provider.embed_single(query)
                    if stage_timings is not None:
                        stage_timings["hybrid_embed_ms"] = _elapsed_ms(t_embed)
                t_vec = time.perf_counter()
                vector_results = await self.vector_store.search(
                    query_vector=query_vector,
                    top_k=top_k * 2,  # 多取一些用于融合
                    filters=filters,
                )
                if stage_timings is not None:
                    stage_timings["hybrid_vector_ms"] = _elapsed_ms(t_vec)
            except VectorStoreError as e:
                logger.warning(
                    "向量检索故障，hybrid 降级",
                    extra={"degraded": True, "stage": "hybrid_vector"},
                    exc_info=e,
                )
            except Exception as e:
                logger.warning("向量检索失败: %s", e, exc_info=True)

        # BM25 检索（存储不支持时不调用，避免无意义空结果）
        if use_bm25 and self.vector_store.supports_bm25():
            try:
                t_bm = time.perf_counter()
                bm25_results = await self.vector_store.search_bm25(
                    query=query,
                    top_k=top_k * 2,
                    filters=filters,
                )
                if stage_timings is not None:
                    stage_timings["hybrid_bm25_ms"] = _elapsed_ms(t_bm)
            except VectorStoreError as e:
                logger.warning(
                    "BM25 检索故障，hybrid 降级",
                    extra={"degraded": True, "stage": "hybrid_bm25"},
                    exc_info=e,
                )
            except Exception as e:
                logger.warning("BM25检索失败: %s", e, exc_info=True)

        if stage_timings is not None:
            stage_timings.setdefault("hybrid_rrf_ms", 0)

        # 融合结果
        if not vector_results and not bm25_results:
            return []

        # 向量有结果、BM25 无结果时与 use_bm25=False 一致（余弦分），避免单臂 RRF 与纯向量/阈值尺度不一致
        if use_vector and use_bm25 and vector_results and not bm25_results:
            return [
                FusedResult(
                    chunk_id=r.chunk_id,
                    document_id=r.document_id,
                    content=r.content,
                    score=r.score,
                    vector_score=r.score,
                    vector_rank=i + 1,
                    metadata=r.metadata,
                )
                for i, r in enumerate(vector_results[:top_k])
            ]

        # 如果只启用了一种检索，直接返回
        if not use_vector:
            return [
                FusedResult(
                    chunk_id=r.chunk_id,
                    document_id=r.document_id,
                    content=r.content,
                    score=r.score,
                    bm25_score=r.score,
                    bm25_rank=i + 1,
                    metadata=r.metadata,
                )
                for i, r in enumerate(bm25_results[:top_k])
            ]

        if not use_bm25:
            return [
                FusedResult(
                    chunk_id=r.chunk_id,
                    document_id=r.document_id,
                    content=r.content,
                    score=r.score,
                    vector_score=r.score,
                    vector_rank=i + 1,
                    metadata=r.metadata,
                )
                for i, r in enumerate(vector_results[:top_k])
            ]

        # RRF融合
        t_rrf = time.perf_counter()
        fused_results = self.rrf_fusion.fuse(
            vector_results=vector_results,
            bm25_results=bm25_results,
            vector_weight=self.vector_weight,
            bm25_weight=self.bm25_weight,
        )
        if stage_timings is not None:
            stage_timings["hybrid_rrf_ms"] = _elapsed_ms(t_rrf)

        return fused_results[:top_k]
