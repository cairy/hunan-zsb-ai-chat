"""按问句类型为各检索块分配上下文字符预算。"""

from typing import List, Optional

from services.core.rag.retrieval import RetrievalResult
from services.core.rag.signals import (
    is_eligibility_focus_query,
    is_exam_subjects_focus_query,
    is_time_focus_query,
)


def _compute_eligibility_content_budgets(
    results: List[RetrievalResult], usable: int
) -> List[int]:
    """资格类：《实施方案》等政策块占更高比例。"""
    n = len(results)
    base = max(320, usable // n)
    if n == 0:
        return []
    policy_idx = [
        i
        for i, r in enumerate(results)
        if any(
            k in (r.metadata.get("document_title") or "")
            for k in ("实施方案", "招生工作", "工作实施")
        )
    ]
    if not policy_idx:
        return [base] * n
    others_n = n - len(policy_idx)
    pol_set = set(policy_idx)
    if others_n == 0:
        return [max(400, usable // n)] * n
    pol_each = max(500, int(usable * 0.72) // len(policy_idx))
    rest = usable - pol_each * len(policy_idx)
    oth_each = max(260, rest // others_n)
    budgets = [pol_each if i in pol_set else oth_each for i in range(n)]
    total = sum(budgets)
    if total <= usable:
        return budgets
    scale = usable / total
    return [max(260, int(b * scale)) for b in budgets]


def _compute_exam_subject_content_budgets(
    results: List[RetrievalResult], usable: int
) -> List[int]:
    """考试科目类：把绝大部分可用预算让给标题含「考试科目」的块（内含全量科目表）。"""
    n = len(results)
    if n == 0:
        return []
    exam_ix = [
        i
        for i, r in enumerate(results)
        if "考试科目" in (r.metadata.get("document_title") or "")
    ]
    if not exam_ix:
        b = max(320, usable // n)
        return [b] * n
    rest_ix = [i for i in range(n) if i not in exam_ix]
    # 考试科目块不再承载整表，约一半预算即可（其余给实施方案/平台说明等）
    exam_pool = max(usable - 120, int(usable * 0.52))
    per_ex = max(420, exam_pool // len(exam_ix))
    if rest_ix:
        per_rest = max(220, (usable - per_ex * len(exam_ix)) // len(rest_ix))
    else:
        per_rest = 0
    budgets = [per_ex if i in exam_ix else per_rest for i in range(n)]
    total = sum(budgets)
    if total <= usable:
        return budgets
    scale = usable / total
    return [max(200, int(b * scale)) for b in budgets]


def _compute_time_query_content_budgets(
    results: List[RetrievalResult], usable: int
) -> List[int]:
    """时间类问题：为含「日程」标题的参考条分配更高配额，便于整表进入 Prompt。"""
    n = len(results)
    base = max(320, usable // n)
    if n == 0:
        return []
    sched_positions = [
        i
        for i, r in enumerate(results)
        if any(m in (r.metadata.get("document_title") or "") for m in ("日程", "关键日程"))
    ]
    if not sched_positions:
        return [base] * n
    others_n = n - len(sched_positions)
    sched_set = set(sched_positions)
    if others_n == 0:
        return [max(400, usable // n)] * n
    sched_each = max(450, int(usable * 0.62) // len(sched_positions))
    rest = usable - sched_each * len(sched_positions)
    other_each = max(280, rest // others_n)
    budgets = [sched_each if i in sched_set else other_each for i in range(n)]
    total = sum(budgets)
    if total <= usable:
        return budgets
    scale = usable / total
    return [max(260, int(b * scale)) for b in budgets]


def _rebalance_budgets_by_chunk_type(
    results: List[RetrievalResult],
    budgets: List[int],
    total_usable: int,
    query: Optional[str],
) -> List[int]:
    """按块类型（政策句、表窗、日程标题等）微调各块字符预算。"""
    if not results or not budgets:
        return budgets
    weighted: List[float] = []
    for r, b in zip(results, budgets):
        section_type = r.metadata.get("section_type") or ""
        w = float(b)
        if is_eligibility_focus_query(query) and r.metadata.get("is_policy_clause"):
            w *= 1.4
        if is_exam_subjects_focus_query(query) and section_type == "table_window":
            w *= 1.35
        if is_time_focus_query(query) and "日程" in (
            r.metadata.get("document_title") or ""
        ):
            w *= 1.3
        if section_type == "narrative" and not r.metadata.get("is_policy_clause"):
            w *= 0.85
        weighted.append(max(120.0, w))

    total = sum(weighted)
    if total <= 0:
        return budgets
    scaled = [max(120, int(total_usable * w / total)) for w in weighted]
    overflow = sum(scaled) - total_usable
    i = len(scaled) - 1
    while overflow > 0 and i >= 0:
        reducible = max(0, scaled[i] - 120)
        dec = min(overflow, reducible)
        scaled[i] -= dec
        overflow -= dec
        i -= 1
    return scaled
