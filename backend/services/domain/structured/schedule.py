"""关键日程结构化查询：给定 stage_hint，执行关键日程查表。纯函数。"""

from __future__ import annotations

from sqlmodel import Session

from repositories.zsb_data_repo import ZSB_DATASET_SCHEDULE, ZsbDataRepository
from services.core.types import QueryResult, RecognizedIntent
from services.domain.zsb.messaging.structured_query_messages import (
    format_schedule_no_local_data,
    format_schedule_success,
)


def resolve(intent: RecognizedIntent, session: Session) -> QueryResult:
    """
    给定 stage_hint（如有）查询关键日程，无状态机，无 pending。
    槽位由 intent 层保证。
    """
    repo = ZsbDataRepository(session)
    dmodel = repo.get_dataset_by_key(ZSB_DATASET_SCHEDULE)
    url, howto = (
        (dmodel.user_self_service_url, dmodel.user_howto_steps)
        if dmodel
        else ("https://zsb.hneao.cn/ks/", None)
    )

    if not dmodel or dmodel.id is None:
        return QueryResult(
            found=False,
            content=format_schedule_no_local_data("no_dataset", url, howto),
        )

    full_all = repo.list_schedule(dmodel.id, stage_hint=None)
    if not full_all:
        return QueryResult(
            found=False,
            content=format_schedule_no_local_data("no_rows", url, howto),
        )

    hint = (intent.slots.get("stage_hint") or "").strip()[:20] or None
    sched = repo.list_schedule(dmodel.id, stage_hint=hint)
    line_items = [
        f"- {s.stage_name}：{s.time_expression or '见官网'}" for s in sched
    ]
    return QueryResult(
        found=True,
        content=format_schedule_success(
            line_items,
            url,
            howto,
            user_hint_snippet=hint or "",
        ),
    )
