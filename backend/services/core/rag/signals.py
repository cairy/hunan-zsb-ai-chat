"""
跨 knowledge / retrieval / routing 的查询意图信号与日程子串表，避免多处规则分叉。
"""

from __future__ import annotations

import re
from typing import Optional

# ---------------------------------------------------------------------------
# 日程 / 资格子串表（与 knowledge 内重排、摘录职责一致；单源维护）
# ---------------------------------------------------------------------------

SCHEDULE_STAGE_SIGNALS = (
    "时间",
    "日程",
    "注册",
    "安排",
    "何时",
    "哪天",
    "截止",
    "开始",
    "志愿",
    "填报",
    "准考证",
    "成绩",
    "录取",
    "考试时间",
    "统考",
    "笔试",
)

# 重排与「时间类」粗判：与 STAGE 一致（不含单独「报名」）
SCHEDULE_REORDER_HINTS = SCHEDULE_STAGE_SIGNALS

# 《关键日程》chunk 摘录：在 STAGE 上多「报名」
TIME_QUERY_HINTS = SCHEDULE_STAGE_SIGNALS + ("报名",)

ELIGIBILITY_QUERY_HINTS = (
    "条件",
    "资格",
    "要求",
    "能不能",
    "是否符合",
    "招生对象",
    "谁能",
    "哪些人",
    "报考资格",
    "报名条件",
    "报考要求",
    "符合什么",
    "需要满足",
)

TIME_EXTRA_HINTS = ("什么时候", "几号", "多久", "几点")


def exam_subjects_merge_hint(query: str) -> bool:
    """
    检索侧合并考试科目文档块等：与 knowledge 中「考试科目」前两路判定一致。
    """
    if not query:
        return False
    if "考试科目" in query:
        return True
    if "考试要求" in query and ("科目" in query or "招生专业" in query or "专业课" in query):
        return True
    return False


def is_exam_subjects_focus_query(query: Optional[str]) -> bool:
    """用户关心「考什么/科目与大纲」而非报名时间或报考资格条件。"""
    if not query:
        return False
    if exam_subjects_merge_hint(query):
        return True
    if "科目" in query and re.search(r"(会考|考哪些|考什么|考几门)", query):
        return True
    return False


def is_eligibility_focus_query(query: Optional[str]) -> bool:
    """用户侧重报考资格/条件/要求（与考试科目类问题区分）。"""
    if not query:
        return False
    # 「考试要求」「考试科目」中的「要求」不等于「报考资格/条件」；单独匹配「要求」会误伤
    # 「各招生专业考试科目与考试要求」类问题，勿走资格类重排与实施方案「招生对象」截取。
    if is_exam_subjects_focus_query(query):
        return False
    return any(h in query for h in ELIGIBILITY_QUERY_HINTS)


def is_time_focus_query(query: Optional[str]) -> bool:
    """用户侧重日程/节点/时间线（与资格类、考试科目类区分）。"""
    if not query or is_eligibility_focus_query(query):
        return False
    if is_exam_subjects_focus_query(query):
        return False
    # 成绩查询方式/复核/流程类问题不属于纯时间查询，避免日程类 chunk 优先挤占成绩公告内容
    if "成绩" in query and any(k in query for k in ("查询方式", "复核", "流程", "怎么查", "如何查")):
        return False
    if any(h in query for h in SCHEDULE_REORDER_HINTS + TIME_EXTRA_HINTS):
        return True
    if "报名" in query and all(x not in query for x in ("条件", "资格", "要求")):
        return True
    return False
