"""RAG 检索结果在 chunk 级的合并与裁剪（与最终答案字符串清洗的 postprocess 区分）。"""

from __future__ import annotations

import logging
from typing import List, TYPE_CHECKING

from services.core.rag.signals import exam_subjects_merge_hint
from services.core.rag.exam_chunks import (
    _EXAM_SUBJECTS_DOC_MERGE_MAX_CHARS,
    _exam_subjects_table_window_from_chunks,
)

if TYPE_CHECKING:
    from services.core.rag.retrieval import RetrievalResult
    from services.infra.vector.base import VectorStore

logger = logging.getLogger("retrieval.pipeline")

_SCHEDULE_DOC_MERGE_MAX_CHARS = 12000


class ResultFilterService:
    """日程/考试科目等命中后的跨 chunk 合并与表窗口提取。"""

    def __init__(self, vector_store: "VectorStore"):
        self._vector_store = vector_store

    def _schedule_hit_needs_merge(self, r: "RetrievalResult") -> bool:
        title = r.metadata.get("document_title") or ""
        if "日程" not in title:
            return False
        c = r.content or ""
        if "| 阶段代码" in c or "## 日程总表" in c:
            return False
        return True

    def _exam_subjects_hit_needs_merge(self, r: "RetrievalResult") -> bool:
        title = r.metadata.get("document_title") or ""
        if "考试科目" not in title:
            return False
        c = r.content or ""
        if "## 全量科目一览表" in c:
            return False
        if "| 院校代码 | 院校名称 | 招生专业代码 |" in c:
            return False
        return True

    async def merge_exam_subjects_doc_chunks(
        self, results: List["RetrievalResult"]
    ) -> List["RetrievalResult"]:
        if not results:
            return results
        max_chars = _EXAM_SUBJECTS_DOC_MERGE_MAX_CHARS
        seen_docs: set = set()
        out: List["RetrievalResult"] = []
        for r in results:
            if r.document_id in seen_docs:
                continue
            if not self._exam_subjects_hit_needs_merge(r):
                out.append(r)
                seen_docs.add(r.document_id)
                continue
            try:
                parts = await self._vector_store.list_chunks_by_document(r.document_id)
            except Exception as e:
                logger.warning("考试科目文档合并拉取失败: %s", e, exc_info=True)
                out.append(r)
                seen_docs.add(r.document_id)
                continue
            if not parts:
                out.append(r)
                seen_docs.add(r.document_id)
                continue
            merged = _exam_subjects_table_window_from_chunks(parts, max_chars)
            seen_docs.add(r.document_id)
            out.append(
                type(r)(
                    chunk_id=r.chunk_id,
                    document_id=r.document_id,
                    content=merged,
                    score=r.score,
                    rank=r.rank,
                    metadata=dict(r.metadata),
                    vector_score=r.vector_score,
                    bm25_score=r.bm25_score,
                    rerank_score=r.rerank_score,
                )
            )
        return out

    async def merge_schedule_doc_chunks(
        self, results: List["RetrievalResult"]
    ) -> List["RetrievalResult"]:
        if not results:
            return results
        max_chars = _SCHEDULE_DOC_MERGE_MAX_CHARS
        seen_docs: set = set()
        out: List["RetrievalResult"] = []
        for r in results:
            if r.document_id in seen_docs:
                out.append(r)
                continue
            if not self._schedule_hit_needs_merge(r):
                out.append(r)
                continue
            try:
                parts = await self._vector_store.list_chunks_by_document(r.document_id)
            except Exception as e:
                logger.warning("日程文档合并拉取失败: %s", e, exc_info=True)
                out.append(r)
                continue
            if not parts:
                out.append(r)
                continue
            texts = [p.content for p in parts if p.content]
            merged = "\n\n".join(texts)
            if len(merged) > max_chars:
                merged = merged[:max_chars] + "\n\n…（已截断）"
            seen_docs.add(r.document_id)
            out.append(
                type(r)(
                    chunk_id=r.chunk_id,
                    document_id=r.document_id,
                    content=merged,
                    score=r.score,
                    rank=r.rank,
                    metadata=dict(r.metadata),
                    vector_score=r.vector_score,
                    bm25_score=r.bm25_score,
                    rerank_score=r.rerank_score,
                )
            )
        return out

    async def apply(self, results: List["RetrievalResult"], query: str) -> List["RetrievalResult"]:
        merged = await self.merge_schedule_doc_chunks(results)
        if exam_subjects_merge_hint(query):
            merged = await self.merge_exam_subjects_doc_chunks(merged)
        return merged
