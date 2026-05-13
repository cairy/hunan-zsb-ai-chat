"""免试竞赛赛项结构化查询：给定赛项名或专业类关键词，查附件4对应表。纯函数。"""

from __future__ import annotations

from typing import List

from sqlmodel import Session

from config.app import ZSB_DEFAULT_SELF_SERVICE_URL
from repositories.zsb_data_repo import (
    ZSB_DATASET_COMPETITION_EXEMPTION,
    ZsbDataRepository,
)
from services.core.types import QueryResult, RecognizedIntent
from services.domain.zsb.query_profiles import get_structured_query_profile
from services.domain.zsb.messaging.structured_query_messages import (
    format_competition_exemption_cross,
    format_competition_exemption_hits,
    format_competition_exemption_platform_only,
)


def resolve(intent: RecognizedIntent, session: Session) -> QueryResult:
    """
    查本地免试竞赛赛项对应表。

    支持三种查询模式：
    1. 只有 competition_hint（赛项名）：列出该赛项对应的专科专业类
    2. 只有 major_hint（专业/专业类名）：列出该专业类可参加的免试竞赛赛项
    3. 两者都有（如"我得了软件测试奖，学计算机应用技术"）：
       先查赛项对应的专业类，再判断用户提到的专业是否在对应范围内

    无状态机，无 pending。
    """
    competition_hint = (intent.slots.get("competition_hint") or "").strip()
    major_hint = (intent.slots.get("major_hint") or "").strip()

    repo = ZsbDataRepository(session)
    d = repo.get_dataset_by_key(ZSB_DATASET_COMPETITION_EXEMPTION)
    url, howto = (
        (d.user_self_service_url, d.user_howto_steps)
        if d and d.user_self_service_url
        else (ZSB_DEFAULT_SELF_SERVICE_URL or "https://zsb.hneao.cn/ks/", None)
    )

    if not d or d.id is None:
        return QueryResult(
            found=False,
            content=format_competition_exemption_platform_only(url, howto),
        )

    profile = get_structured_query_profile(ZSB_DATASET_COMPETITION_EXEMPTION)
    limit = profile.list_max_items if profile.list_max_items > 0 else 40

    data_as_of = ""
    run = repo.get_latest_ingest_run(d.id, ok_only=True)
    if run and run.fetched_at:
        data_as_of = run.fetched_at.strftime("%Y-%m-%d %H:%M") + " UTC"

    # 模式3：两者都有，做交叉验证
    if competition_hint and major_hint:
        comp_rows = repo.search_competition_exemption(
            d.id, competition_hint, search_by_major=False, limit=limit
        )
        if not comp_rows:
            miss = (
                f"在本地免试竞赛对应表内未找到赛项「{competition_hint}」的记录，"
                f"无法判断「{major_hint}」是否在其对应范围内。"
                "\n\n"
            )
            return QueryResult(
                found=False,
                content=miss + format_competition_exemption_platform_only(url, howto),
                source_meta={"url": url, "howto": howto},
            )

        # 判断 major_hint 是否在赛项对应的专业类中
        matched = _major_in_rows(major_hint, comp_rows)
        ans = format_competition_exemption_cross(
            competition_hint=competition_hint,
            major_hint=major_hint,
            rows=comp_rows,
            matched=matched,
            url=url,
            howto=howto,
            data_as_of=data_as_of,
            list_max_items=limit,
        )
        return QueryResult(
            found=True,
            content=ans,
            sources=[{"title": "免试竞赛赛项对应关系（本地节选）", "source_type": "structured", "url": url}],
            source_meta={"url": url, "howto": howto},
        )

    # 模式1：只有赛项名
    if competition_hint:
        rows = repo.search_competition_exemption(
            d.id, competition_hint, search_by_major=False, limit=limit
        )
        if not rows:
            miss = (
                f"**说明**：在已同步的本地免试竞赛对应表内**未找到**赛项「{competition_hint}」的记录。"
                "\n\n"
            )
            return QueryResult(
                found=False,
                content=miss + format_competition_exemption_platform_only(url, howto),
                source_meta={"url": url, "howto": howto},
            )
        ans = format_competition_exemption_hits(
            rows,
            query_hint=competition_hint,
            query_mode="by_competition",
            platform_url=url,
            howto=howto,
            data_as_of=data_as_of,
            list_max_items=limit,
        )
        return QueryResult(
            found=True,
            content=ans,
            sources=[{"title": "免试竞赛赛项对应关系（本地节选）", "source_type": "structured", "url": url}],
            source_meta={"url": url, "howto": howto},
        )

    # 模式2：只有专业/专业类名
    if major_hint:
        rows = repo.search_competition_exemption(
            d.id, major_hint, search_by_major=True, limit=limit
        )
        if not rows:
            miss = (
                f"**说明**：在已同步的本地免试竞赛对应表内**未找到**与「{major_hint}」相关的记录。"
                "\n\n"
            )
            return QueryResult(
                found=False,
                content=miss + format_competition_exemption_platform_only(url, howto),
                source_meta={"url": url, "howto": howto},
            )
        ans = format_competition_exemption_hits(
            rows,
            query_hint=major_hint,
            query_mode="by_major",
            platform_url=url,
            howto=howto,
            data_as_of=data_as_of,
            list_max_items=limit,
        )
        return QueryResult(
            found=True,
            content=ans,
            sources=[{"title": "免试竞赛赛项对应关系（本地节选）", "source_type": "structured", "url": url}],
            source_meta={"url": url, "howto": howto},
        )

    # 无 hint：引导上平台
    return QueryResult(
        found=False,
        content=format_competition_exemption_platform_only(url, howto),
    )


def _major_in_rows(major_hint: str, rows: List) -> bool:
    """判断 major_hint 是否匹配 rows 中的任一专业类名称或代码。"""
    h = major_hint.strip()
    if not h:
        return False
    for r in rows:
        code = (getattr(r, "major_category_code", None) or "").strip()
        name = (getattr(r, "major_category_name", None) or "").strip()
        if h in code or h in name:
            return True
    return False
