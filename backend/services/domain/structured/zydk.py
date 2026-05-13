"""专本对应结构化查询：给定 zkzy_hint，执行专本查表。纯函数。"""

from __future__ import annotations


from sqlmodel import Session

from config.app import ZSB_DEFAULT_SELF_SERVICE_URL
from repositories.zsb_data_repo import ZSB_DATASET_ZYDK, ZsbDataRepository
from services.core.types import QueryResult, RecognizedIntent
from services.domain.zsb.query_profiles import get_structured_query_profile
from services.domain.zsb.messaging.structured_query_messages import (
    format_zydk_hits,
    format_zydk_platform_only,
)


def resolve(intent: RecognizedIntent, session: Session) -> QueryResult:
    """
    给定 zkzy_hint（专科专业关键词）查本地专本表。
    若无 hint，返回 platform_only 引导；无状态机，无 pending。
    """
    hint = (intent.slots.get("zkzy_hint") or "").strip()
    if not hint:
        # 无 hint：不回落 RAG，直接告知请查阅省平台
        repo = ZsbDataRepository(session)
        d = repo.get_dataset_by_key(ZSB_DATASET_ZYDK)
        url, howto = (
            (d.user_self_service_url, d.user_howto_steps)
            if d and d.user_self_service_url
            else (ZSB_DEFAULT_SELF_SERVICE_URL or "https://zsb.hneao.cn/ks/", None)
        )
        return QueryResult(
            found=False,
            content=format_zydk_platform_only(url, howto),
        )

    repo = ZsbDataRepository(session)
    d = repo.get_dataset_by_key(ZSB_DATASET_ZYDK)
    url, howto = (
        (d.user_self_service_url, d.user_howto_steps)
        if d and d.user_self_service_url
        else (ZSB_DEFAULT_SELF_SERVICE_URL or "https://zsb.hneao.cn/ks/", None)
    )

    if not d or d.id is None:
        return QueryResult(
            found=False,
            content=format_zydk_platform_only(url, howto),
        )

    profile = get_structured_query_profile(ZSB_DATASET_ZYDK)
    limit = profile.list_max_items
    rows = repo.search_zydk(d.id, hint, None, limit=limit)

    data_as_of = ""
    run = repo.get_latest_ingest_run(d.id, ok_only=True)
    if run and run.fetched_at:
        data_as_of = run.fetched_at.strftime("%Y-%m-%d %H:%M") + " UTC"

    if not rows:
        miss = (
            f"**说明**：在已同步的本地专本表内**未找到**与「{hint}」直接匹配的对照行。"
            "\n\n"
        )
        return QueryResult(
            found=False,
            content=miss + format_zydk_platform_only(url, howto),
            source_meta={"url": url, "howto": howto},
        )

    ans = format_zydk_hits(
        rows,
        hint,
        url,
        howto=howto,
        data_as_of=data_as_of,
        list_max_items=limit,
    )
    return QueryResult(
        found=True,
        content=ans,
        sources=[{"title": "专本专业对应关系（本地节选）", "source_type": "structured", "url": url}],
        source_meta={"url": url, "howto": howto},
    )
