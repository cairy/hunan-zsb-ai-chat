"""检索块重排与按问句类型的日程块剔除（进入 Prompt 前的顺序与噪声控制）。"""

from typing import List, Optional

from services.core.rag.retrieval import RetrievalResult
from services.core.rag.signals import (
    SCHEDULE_REORDER_HINTS,
    is_eligibility_focus_query,
    is_exam_subjects_focus_query,
)


def _chunk_title_is_schedule_calendar_doc(title: str) -> bool:
    """标题侧判断是否为《关键日程》类文档（与「考试科目」数据表区分）。"""
    t = title or ""
    if "考试科目" in t:
        return False
    return "关键日程" in t or "日程" in t


def _is_operational_fee_payment_howto_query(query: Optional[str]) -> bool:
    """
    用户问「怎么缴费 / 流程」等操作类问题，而非问「缴费哪天截止」等时间节点。
    此时不宜把《关键日程》整表塞进 Prompt，易产生无关表格与臆断表述。
    """
    if not query or "缴费" not in query:
        return False
    # 明确问时间/节点 → 保留日程类摘录，由原则9决定是否呈现表
    if any(
        x in query
        for x in (
            "什么时候",
            "何时",
            "哪天",
            "几号",
            "截止时间",
            "截止日期",
            "日程",
            "阶段",
            "起止",
        )
    ):
        return False
    return any(
        x in query
        for x in (
            "如何",
            "怎么",
            "怎样",
            "流程",
            "步骤",
            "操作",
            "在哪",
            "哪里",
            "通过什么",
            "网上支付",
        )
    )


def _prioritize_eligibility_chunks(
    results: List[RetrievalResult],
) -> List[RetrievalResult]:
    """报考/资格条件类：把《实施方案》等政策正文提前于《关键日程》等结构化表。"""
    if len(results) < 2:
        return results
    policy_keywords = ("实施方案", "招生工作", "工作实施", "普通高等学校专升本")
    policy = [
        r
        for r in results
        if any(k in (r.metadata.get("document_title") or "") for k in policy_keywords)
    ]
    if not policy:
        return results
    rest = [r for r in results if r not in policy]
    return policy + rest


def _prioritize_exam_subject_chunks(
    results: List[RetrievalResult], query: Optional[str]
) -> List[RetrievalResult]:
    """考试科目类：把标题含「考试科目」的官方列表/摘录置于 [1]，减少模型先复述实施方案中的报考条件。"""
    if not query or len(results) < 2:
        return results
    if not is_exam_subjects_focus_query(query):
        return results
    exam = [
        r
        for r in results
        if "考试科目" in (r.metadata.get("document_title") or "")
    ]
    if not exam:
        return results
    rest = [r for r in results if r not in exam]
    return exam + rest


def _prioritize_schedule_chunks(
    results: List[RetrievalResult], query: Optional[str]
) -> List[RetrievalResult]:
    """时间类问题把「日程」标题的片段提前，避免日程表落在被截断的末位。"""
    if not query or len(results) < 2:
        return results
    if is_eligibility_focus_query(query):
        return results
    if is_exam_subjects_focus_query(query):
        return results
    # 成绩查询方式/复核/流程类问题不优先日程，确保成绩公告文档内容可见
    if "成绩" in query and any(k in query for k in ("查询方式", "复核", "流程", "怎么查", "如何查")):
        return results
    if not any(h in query for h in SCHEDULE_REORDER_HINTS):
        return results
    sched = [
        r
        for r in results
        if "日程" in (r.metadata.get("document_title") or "")
        or "关键日程" in (r.metadata.get("document_title") or "")
    ]
    if not sched:
        return results
    rest = [r for r in results if r not in sched]
    return sched + rest


def _reorder_chunks_for_query(
    results: List[RetrievalResult], query: Optional[str]
) -> List[RetrievalResult]:
    """资格类优先政策条文；考试科目类优先「考试科目」文档；否则日程类优先关键日程。"""
    if not results:
        return results
    if query and is_eligibility_focus_query(query):
        return _prioritize_eligibility_chunks(results)
    ordered = _prioritize_exam_subject_chunks(results, query)
    return _prioritize_schedule_chunks(ordered, query)


def _drop_schedule_chunks_for_exam_subject_focus(
    results: List[RetrievalResult], query: Optional[str]
) -> List[RetrievalResult]:
    """
    用户仅问考试科目/考查要求时，从 Prompt 中去掉《关键日程》等片段，
    避免模型照抄「日程总表」；若去尽后为空则回退原列表，避免无上下文。
    """
    if not results or not query or not is_exam_subjects_focus_query(query):
        return results
    kept = [
        r
        for r in results
        if not _chunk_title_is_schedule_calendar_doc(
            r.metadata.get("document_title") or ""
        )
    ]
    return kept if kept else results


def _drop_schedule_chunks_for_operational_fee_query(
    results: List[RetrievalResult], query: Optional[str]
) -> List[RetrievalResult]:
    if not results or not query or not _is_operational_fee_payment_howto_query(query):
        return results
    kept = [
        r
        for r in results
        if not _chunk_title_is_schedule_calendar_doc(
            r.metadata.get("document_title") or ""
        )
    ]
    return kept if kept else results
