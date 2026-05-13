"""
意图范例的进程内向量索引：启动或首次使用时批量嵌入，内存中归一化向量 + 余弦检索。
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import yaml

from services.core.embedding.provider import EmbeddingProvider


def _normalize(vec: Sequence[float]) -> List[float]:
    s = math.sqrt(sum(v * v for v in vec))
    if s <= 0:
        return list(vec)
    return [v / s for v in vec]


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


@dataclass(frozen=True)
class IntentExampleRow:
    """索引中的一行：一条 query 文本对应一条范例记录。"""

    example_id: str
    query_text: str
    primary: str
    slots: Dict[str, str]


@dataclass
class IntentRetrievalHit:
    """单条检索结果，供管道判定置信带或注入意图 LLM。"""

    example_id: str
    query_text: str
    primary: str
    slots: Dict[str, str]
    score: float


class IntentExampleIndex:
    """
    内存矩阵检索：行向量已 L2 归一化，查询向量归一化后点积即余弦相似度。
    """

    def __init__(self, rows: List[IntentExampleRow]) -> None:
        self._rows = rows
        self._matrix: List[List[float]] = []  # 与 _rows 等长，已归一化
        self._built = False

    @property
    def is_empty(self) -> bool:
        return not self._rows

    @classmethod
    def empty(cls) -> "IntentExampleIndex":
        return cls([])

    @classmethod
    def from_yaml_file(cls, path: Path) -> "IntentExampleIndex":
        if not path.is_file():
            return cls.empty()
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        ex_list = raw.get("examples") or []
        if not isinstance(ex_list, list):
            return cls.empty()
        rows: List[IntentExampleRow] = []
        for i, block in enumerate(ex_list):
            if not isinstance(block, dict):
                continue
            eid = str(block.get("id") or f"ex_{i}").strip()
            primary = str(block.get("primary") or "").strip().lower()
            queries = block.get("queries") or []
            if not isinstance(queries, list) or not primary:
                continue
            slots: Dict[str, str] = {}
            sr = block.get("slots")
            if isinstance(sr, dict):
                for k, v in sr.items():
                    if v is not None:
                        slots[str(k).strip()] = str(v).strip()
            for q in queries:
                qt = str(q).strip()
                if qt:
                    rows.append(
                        IntentExampleRow(
                            example_id=eid,
                            query_text=qt,
                            primary=primary,
                            slots=dict(slots),
                        )
                    )
        return cls(rows)

    async def build(self, embedding: EmbeddingProvider) -> None:
        """对所有 query_text 批量嵌入并填充矩阵。"""
        if self._built or not self._rows:
            self._built = True
            return
        texts = [r.query_text for r in self._rows]
        batches = embedding.split_batch(texts)
        merged: List[List[float]] = []
        for batch in batches:
            merged.extend(await embedding.embed(batch))
        if len(merged) != len(self._rows):
            self._matrix = []
            self._built = True
            return
        self._matrix = [_normalize(v) for v in merged]
        self._built = True

    def search(
        self, query_vec: Sequence[float], top_k: int
    ) -> Tuple[List[IntentRetrievalHit], float]:
        """
        返回 (hits 按分数降序, margin)，margin = score1 - score2；仅一条时 score2=0。
        """
        qn = _normalize(query_vec)
        k = max(1, top_k)
        scored: List[Tuple[float, int]] = []
        for i, row_v in enumerate(self._matrix):
            if i >= len(self._rows):
                break
            s = _dot(qn, row_v)
            scored.append((s, i))
        scored.sort(key=lambda x: x[0], reverse=True)
        top = scored[:k]
        hits: List[IntentRetrievalHit] = []
        for s, idx in top:
            r = self._rows[idx]
            hits.append(
                IntentRetrievalHit(
                    example_id=r.example_id,
                    query_text=r.query_text,
                    primary=r.primary,
                    slots=dict(r.slots),
                    score=float(s),
                )
            )
        margin = 0.0
        if len(scored) >= 2:
            margin = float(scored[0][0] - scored[1][0])
        elif len(scored) == 1:
            margin = 1.0
        return hits, margin


_index_singleton: Optional[IntentExampleIndex] = None
_index_lock = asyncio.Lock()


async def get_or_build_intent_example_index(
    path: Path,
    embedding: EmbeddingProvider,
) -> IntentExampleIndex:
    """
    进程内单例：首次调用时从 YAML 构建并嵌入；后续复用同一矩阵。
    """
    global _index_singleton
    async with _index_lock:
        if _index_singleton is None:
            idx = IntentExampleIndex.from_yaml_file(path)
            await idx.build(embedding)
            _index_singleton = idx
        return _index_singleton


def reset_intent_example_index_for_tests() -> None:
    """测试用：清空单例。"""
    global _index_singleton
    _index_singleton = None
