"""检索领域共用类型。

把 ``RetrievalResult`` / ``SearchContext`` 从 ``retrieval.py`` 抽出到这里，
便于 ``threshold.py`` / ``diversity.py`` 等纯函数模块直接依赖，避免反向 import。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from services.core.rag.rewrite import RewrittenQuery


@dataclass
class RetrievalResult:
    """检索结果（扩展的 SearchResult）"""

    chunk_id: str
    document_id: str
    content: str
    score: float
    rank: int
    metadata: Dict[str, Any]
    # Stage 3新增：详细分数信息
    vector_score: float = 0.0
    bm25_score: float = 0.0
    rerank_score: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "content": self.content,
            "score": self.score,
            "rank": self.rank,
            "metadata": self.metadata,
            "vector_score": self.vector_score,
            "bm25_score": self.bm25_score,
            "rerank_score": self.rerank_score,
        }


@dataclass
class SearchContext:
    """搜索上下文，记录检索过程信息"""

    original_query: str
    rewritten_query: Optional["RewrittenQuery"] = None
    intent: str = "general"
    intent_confidence: float = 0.0
    filters_applied: Dict[str, Any] = field(default_factory=dict)
    retrieval_method: str = "vector"  # vector/bm25/hybrid
    results_before_rerank: int = 0
    results_after_threshold: int = 0
    results_after_rerank: int = 0
    threshold_applied: float = 0.0
    adaptive_threshold_used: bool = False
    threshold_mode: str = ""
    threshold_reason: str = ""
    # 混合检索子阶段（毫秒）；非 hybrid 或未采样时为 -1
    hybrid_embed_ms: int = -1
    hybrid_vector_ms: int = -1
    hybrid_bm25_ms: int = -1
    hybrid_rrf_ms: int = -1
    # Multi-query 扩展
    sub_queries: List[str] = field(default_factory=list)
