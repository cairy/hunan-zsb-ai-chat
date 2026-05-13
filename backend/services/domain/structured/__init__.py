"""Domain Structured 查询层：纯函数，无状态机。"""

from services.domain.structured.dispatcher import dispatch, PRIMARY_TO_RESOLVER
from services.domain.structured.exam_subjects import resolve as resolve_exam
from services.domain.structured.schedule import resolve as resolve_schedule
from services.domain.structured.schools import resolve as resolve_schools
from services.domain.structured.zydk import resolve as resolve_zydk

__all__ = [
    "dispatch",
    "PRIMARY_TO_RESOLVER",
    "resolve_exam",
    "resolve_schedule",
    "resolve_schools",
    "resolve_zydk",
]
