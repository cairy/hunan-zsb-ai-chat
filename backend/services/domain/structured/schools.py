"""招生院校结构化查询：返回本地已同步的院校名单。纯函数。"""

from __future__ import annotations

from typing import Any

from sqlmodel import Session

from repositories.zsb_data_repo import ZSB_DATASET_ENROLLMENT, ZsbDataRepository
from services.core.types import QueryResult, RecognizedIntent
from services.domain.zsb.messaging.structured_query_messages import (
    format_enrollment_no_local_data,
    format_enrollment_school_hit,
    format_enrollment_school_miss,
    format_enrollment_success,
)


def _sort_schools(rows):
    def _key(r):
        code = str(r.university_code or "")
        try:
            return (0, int(code))
        except ValueError:
            return (1, code)
    return sorted(rows, key=_key)


def _resolve_single_school(
    repo: ZsbDataRepository, dataset_id: int, name: str
) -> tuple[bool, Any]:
    """按名称解析单个院校：精确匹配 → 子串唯一匹配 → 多义/未命中。

    Returns:
        (hit, result): hit=True 时 result 为 ZsbSchoolRowModel；
        hit=False 时 result 为候选列表（可能为空或多条）。
    """
    exact = repo.find_school_by_name_exact(dataset_id, name)
    if exact:
        return True, exact

    candidates = repo.find_schools_by_name_substring(dataset_id, name)
    if len(candidates) == 1:
        return True, candidates[0]
    return False, candidates


def resolve(intent: RecognizedIntent, session: Session) -> QueryResult:
    """招生院校查询：纯函数，无状态机。

    行为分支：
    - school 槽位为空 → 返回全量院校名单。
    - school 槽位有值 → 解析为唯一院校后返回确认信息；
      未命中或多义时返回未找到文案。
    """
    repo = ZsbDataRepository(session)
    dmodel = repo.get_dataset_by_key(ZSB_DATASET_ENROLLMENT)
    url, howto = (
        (dmodel.user_self_service_url, dmodel.user_howto_steps)
        if dmodel
        else ("https://zsb.hneao.cn/ks/", None)
    )

    if not dmodel or dmodel.id is None:
        return QueryResult(
            found=False,
            content=format_enrollment_no_local_data(url, howto),
        )

    school_name = (intent.slots.get("school") or "").strip()

    # school 槽位有值：解析并返回单个院校确认信息
    if school_name:
        hit, result = _resolve_single_school(repo, dmodel.id, school_name)
        if hit:
            latest = repo.get_latest_ingest_run(dmodel.id, ok_only=True)
            data_as_of = (
                latest.fetched_at.strftime("%Y-%m-%d %H:%M:%S")
                if latest and latest.fetched_at
                else None
            )
            return QueryResult(
                found=True,
                content=format_enrollment_school_hit(
                    result.university_name or school_name,
                    result.university_code or "",
                    url,
                    howto,
                    data_as_of=data_as_of,
                ),
                sources=[{
                    "title": "招生院校名单（附件1）",
                    "source_type": "structured",
                    "url": url,
                }],
            )
        return QueryResult(
            found=False,
            content=format_enrollment_school_miss(school_name, url, howto),
        )

    # school 槽位为空：返回全量名单
    rows = repo.list_school_rows(dmodel.id)
    if not rows:
        return QueryResult(
            found=False,
            content=format_enrollment_no_local_data(url, howto),
        )

    rows = _sort_schools(rows)

    latest = repo.get_latest_ingest_run(dmodel.id, ok_only=True)
    data_as_of = (
        latest.fetched_at.strftime("%Y-%m-%d %H:%M:%S")
        if latest and latest.fetched_at
        else None
    )

    return QueryResult(
        found=True,
        content=format_enrollment_success(
            rows,
            url,
            howto,
            data_as_of=data_as_of,
        ),
        sources=[{
            "title": "招生院校名单（附件1）",
            "source_type": "structured",
            "url": url,
        }],
    )
