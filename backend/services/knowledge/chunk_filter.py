"""RAG 进入 LLM 前的块级过滤：重排、剔除低效用块。"""

from typing import List, Optional

from services.core.rag.retrieval import RetrievalResult
from services.core.rag.signals import (
    is_eligibility_focus_query,
    is_exam_subjects_focus_query,
    is_time_focus_query,
)

from .reorder import (
    _drop_schedule_chunks_for_exam_subject_focus,
    _drop_schedule_chunks_for_operational_fee_query,
    _reorder_chunks_for_query,
)


def _chunk_utility_score(r: RetrievalResult, query: Optional[str]) -> float:
    content = (r.content or "").strip()
    if not content:
        return 0.0
    score = 0.2
    title = r.metadata.get("document_title") or ""
    section_type = r.metadata.get("section_type") or ""
    is_policy_clause = bool(r.metadata.get("is_policy_clause"))

    if is_eligibility_focus_query(query):
        if is_policy_clause:
            score += 1.0
        if "实施方案" in title or "办法" in title:
            score += 0.6
        if section_type == "table_window":
            score -= 0.4
    elif is_exam_subjects_focus_query(query):
        if section_type == "table_window":
            score += 1.0
        if "考试科目" in title:
            score += 0.6
    elif is_time_focus_query(query):
        if "日程" in title or "关键日程" in title:
            score += 0.9
        if section_type == "table_window":
            score += 0.4
    else:
        if is_policy_clause:
            score += 0.3

    # 源元数据完整性影响可用性
    if (r.metadata.get("document_title") or "") != "未知文档":
        score += 0.2
    return score


def _filter_low_utility_chunks(
    results: List[RetrievalResult], query: Optional[str]
) -> List[RetrievalResult]:
    if len(results) <= 2:
        return results
    scored = [(_chunk_utility_score(r, query), r) for r in results]
    scored.sort(key=lambda x: x[0], reverse=True)
    kept = [r for s, r in scored if s >= 0.35]
    if len(kept) < 2:
        kept = [r for _, r in scored[:2]]
    return kept


def apply_rag_prompt_chunk_filters(
    results: List[RetrievalResult], query: Optional[str]
) -> List[RetrievalResult]:
    """
    RAG 进入 LLM 前的**统一**过滤链（单一入口，避免各处散落补丁）：
    先重排，再按问句类型移除易诱发「整表抄录 / 串题」的《关键日程》块，
    与 `config.RAG_ANCHORING_PREAMBLE`（摘录锚定总则）协同，减少无依据展开。
    """
    ordered = _reorder_chunks_for_query(list(results), query)
    ordered = _drop_schedule_chunks_for_exam_subject_focus(ordered, query)
    ordered = _drop_schedule_chunks_for_operational_fee_query(ordered, query)
    return _filter_low_utility_chunks(ordered, query)
