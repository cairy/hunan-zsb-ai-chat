"""MMR（Maximal Marginal Relevance）多样性选择。

基于向量相似度 + 同文档惩罚 + 内容重叠的复合相似度，
从候选集中贪心挑选 ``top_k`` 个相关又互不重复的结果。
和检索 IO 解耦：``apply_mmr`` 是纯函数；获取候选向量则封装在 ``get_candidate_vectors``。
"""

from __future__ import annotations

import logging
import math
import re
from typing import Dict, List, Optional, TYPE_CHECKING

from services.core.rag.types import RetrievalResult

if TYPE_CHECKING:
    from services.infra.vector.base import VectorStore

logger = logging.getLogger("retrieval.pipeline")


_SAME_DOC_SIMILARITY_PENALTY = 0.3
_CONTENT_OVERLAP_WEIGHT = 0.5


def cosine_similarity(vec1: List[float], vec2: List[float]) -> float:
    """计算两个向量的余弦相似度。"""
    if not vec1 or not vec2 or len(vec1) != len(vec2):
        return 0.0
    dot = sum(a * b for a, b in zip(vec1, vec2))
    norm1 = math.sqrt(sum(a * a for a in vec1))
    norm2 = math.sqrt(sum(b * b for b in vec2))
    if norm1 == 0 or norm2 == 0:
        return 0.0
    return dot / (norm1 * norm2)


def calculate_overlap(text1: str, text2: str) -> float:
    """两段文本的内容重叠度（汉字 2 元 + 拉丁词为单位的 Jaccard）。"""
    words1 = set(re.findall(r"[一-龥]{2,}|[a-zA-Z]+", text1.lower()))
    words2 = set(re.findall(r"[一-龥]{2,}|[a-zA-Z]+", text2.lower()))
    if not words1 or not words2:
        return 0.0
    intersection = len(words1 & words2)
    union = len(words1 | words2)
    return intersection / union if union > 0 else 0.0


async def get_candidate_vectors(
    vector_store: "VectorStore", chunk_ids: List[str]
) -> Dict[str, List[float]]:
    """批量取候选向量；失败时降级为空 dict（MMR 会退化为按 score 排序）。"""
    try:
        return await vector_store.get_vectors_by_chunk_ids(chunk_ids)
    except Exception as e:
        logger.warning("获取候选向量失败: %s", e, exc_info=True)
        return {}


def apply_mmr(
    candidates: List[RetrievalResult],
    *,
    vector_map: Dict[str, List[float]],
    lambda_param: float,
    top_k: int,
) -> List[RetrievalResult]:
    """对候选执行 MMR 贪心选择。

    Args:
        candidates: 候选列表（已按融合分降序）。
        vector_map: chunk_id -> embedding 映射；缺失则相似度按 0 计。
        lambda_param: λ ∈ [0,1]，越大越偏向相关性，越小越偏向多样性。
        top_k: 期望返回数量。
    """
    if len(candidates) <= top_k:
        return list(candidates)

    selected: List[RetrievalResult] = [candidates[0]]
    selected_vectors: List[Optional[List[float]]] = [vector_map.get(candidates[0].chunk_id)]
    remaining = list(candidates[1:])

    while len(selected) < top_k and remaining:
        best_mmr_score = -float("inf")
        best_idx = 0
        best_candidate_vector: Optional[List[float]] = None

        for idx, candidate in enumerate(remaining):
            candidate_vector = vector_map.get(candidate.chunk_id)
            relevance = candidate.score

            # 与已选的最大相似度（综合：向量 + 同文档惩罚 + 内容重叠）
            max_similarity = 0.0
            if candidate_vector is not None:
                for sv in selected_vectors:
                    if sv is not None:
                        max_similarity = max(
                            max_similarity, cosine_similarity(candidate_vector, sv)
                        )

            for s in selected:
                if candidate.document_id == s.document_id:
                    max_similarity = max(max_similarity, _SAME_DOC_SIMILARITY_PENALTY)

            content_sim = 0.0
            for s in selected:
                content_sim = max(content_sim, calculate_overlap(candidate.content, s.content))
            max_similarity = max(max_similarity, content_sim * _CONTENT_OVERLAP_WEIGHT)

            mmr_score = lambda_param * relevance - (1 - lambda_param) * max_similarity
            if mmr_score > best_mmr_score:
                best_mmr_score = mmr_score
                best_idx = idx
                best_candidate_vector = candidate_vector

        selected.append(remaining.pop(best_idx))
        selected_vectors.append(best_candidate_vector)

    return selected
