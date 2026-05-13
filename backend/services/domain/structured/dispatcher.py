"""Structured 查询分派入口：根据 IntentResult.structured 调用对应查询函数。"""

from __future__ import annotations

from typing import List

from services.core.types import QueryResult, RecognizedIntent
from services.domain.structured.competition_exemption import resolve as resolve_competition
from services.domain.structured.exam_subjects import resolve as resolve_exam
from services.domain.structured.schedule import resolve as resolve_schedule
from services.domain.structured.schools import resolve as resolve_schools
from services.domain.structured.zydk import resolve as resolve_zydk

# 用 primary 字符串映射解析函数：与意图 JSON 的 primary 同键，避免为每类查询维护多态子类树。
PRIMARY_TO_RESOLVER = {
    "competition_exemption": resolve_competition,
    "exam_subjects": resolve_exam,
    "key_schedule": resolve_schedule,
    "enrollment_schools": resolve_schools,
    "zydk": resolve_zydk,
}


def dispatch(recognized_list: List[RecognizedIntent], db_session) -> QueryResult:
    """分派第一个 recognized 查询，返回 QueryResult。

    槽位补全（uniqueness）由 intent/ 层在调用前保证；此处只执行查表。
    无状态机，无 pending，直接返回结果。
    """
    if not recognized_list:
        return QueryResult(found=False, content="")
    intent = recognized_list[0]
    resolver = PRIMARY_TO_RESOLVER.get(intent.primary)
    if not resolver:
        return QueryResult(
            found=False,
            content=f"未知查询类型: {intent.primary}",
        )
    return resolver(intent, db_session)
