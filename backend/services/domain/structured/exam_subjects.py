"""
考试科目结构化查询：dispatcher 入口接受 school/major 名或 university_code/enrollment_major_code,
按"先精确、再模糊"两阶段把名解析为代码后查表，返回 QueryResult。

解析顺序：
1. 院校：若已传 university_code 直接用；否则按 ZSB_DATASET_ENROLLMENT 表
   先 find_school_by_name_exact，失败再 find_schools_by_name_substring。
   命中 1 条用其 university_code；≥2 条返回院校多义文案；0 条返回未唯一文案。
2. 专业：若已传 enrollment_major_code 直接用；否则按 ZSB_DATASET_EXAMINATION 表
   find_exam_majors_for_school(uc, major_substring=major) 后，先取精确等于命中。
   精确 1 条用其 enrollment_major_code；候选 ≥2 条返回专业多义文案；候选 0 条返回 not_found。

槽位完整性不再依赖意图层；意图层给名字即可。
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from sqlmodel import Session

from repositories.zsb_data_repo import (
    ZSB_DATASET_ENROLLMENT,
    ZSB_DATASET_EXAMINATION,
    ZsbDataRepository,
)
from services.core.types import QueryResult, RecognizedIntent
from services.domain.zsb.messaging.structured_query_messages import (
    build_exam_hit_reply,
    build_school_majors_list_reply,
    format_exam_major_disambiguation,
    format_exam_new_intent_no_school,
)


def _format_miss(
    session: Session,
    *,
    resolved: Dict[str, str],
) -> str:
    """将 QueryResult.found=False 的各 reason 转换为用户可见文本。"""
    repo = ZsbDataRepository(session)
    d = repo.get_dataset_by_key(ZSB_DATASET_EXAMINATION)
    if d and d.id is not None:
        url = d.user_self_service_url
        how = d.user_howto_steps
    else:
        url = "https://zsb.hneao.cn/ks/"
        how = None

    reason = resolved.get("_reason", "no_dataset")
    from services.domain.zsb.messaging.structured_query_messages import append_platform_block

    platform = append_platform_block(url, how)
    sections: List[str] = []

    if reason == "no_dataset":
        sections.append(
            "**已识别情况**：本助手未配置「各招生专业考试科目」本地数据集，无法按院校+专业查表。"
        )
    elif reason == "empty":
        sections.append(
            "**数据状态**：本地尚未同步**考试科目**全表（或表内无行），"
            "这不是您输入错误，而是本助手侧数据未就绪。"
        )
    elif reason == "not_found":
        un = resolved.get("university_name", "").strip()
        uc = resolved.get("university_code", "").strip()
        mn = resolved.get("enrollment_major", "").strip()
        mc = resolved.get("enrollment_major_code", "").strip()
        if un or uc or mn or mc:
            entry_lines: List[str] = ["**本助手已按下列条目录入检索**："]
            if un or uc:
                entry_lines.append(
                    f"- 本科招生院校：{un}（{uc}）" if uc else f"- 本科招生院校：{un}"
                )
            if mn or mc:
                entry_lines.append(
                    f"- 专升本招生专业：{mn}（{mc}）" if mc else f"- 专升本招生专业：{mn}"
                )
            sections.append("\n".join(entry_lines))
        sections.append(
            "**查询结果**：在**已同步的本地**考试科目表中，"
            "没有与上述组合完全一致的行。"
        )
    else:
        sections.append("未在已同步的本地数据中得到明确结果。请以官方平台公示为准。")

    sections.append(platform)
    return "\n\n".join(sections)


def _resolve_university_code(
    repo: ZsbDataRepository, school_name: str
) -> tuple[Optional[str], Optional[str]]:
    """按 ZSB_DATASET_ENROLLMENT 表把 school 名解析为 (university_code, university_name)。

    返回:
        (uc, un): 命中唯一时返回二元组；多义/未命中/数据集缺失返回 (None, None)。
    """
    name = (school_name or "").strip()
    if not name:
        return None, None
    d_en = repo.get_dataset_by_key(ZSB_DATASET_ENROLLMENT)
    if not d_en or d_en.id is None:
        return None, None

    exact = repo.find_school_by_name_exact(d_en.id, name)
    if exact:
        return (exact.university_code or "").strip(), (exact.university_name or "").strip()

    candidates = repo.find_schools_by_name_substring(d_en.id, name)
    if len(candidates) == 1:
        c = candidates[0]
        return (c.university_code or "").strip(), (c.university_name or "").strip()
    return None, None


def _resolve_major_code(
    repo: ZsbDataRepository,
    examination_dataset_id: int,
    university_code: str,
    major_name: str,
) -> tuple[Optional[str], Optional[str], List[Any]]:
    """在 ZSB_DATASET_EXAMINATION 表内,按 (uc, major substring) 查招生专业行,
    优先精确等于命中。

    返回:
        (mc, mn, candidates): 精确命中唯一 → (mc, mn, []);
        非命中 → (None, None, candidates) 由调用方决定走 not_found 或多义文案。
    """
    name = (major_name or "").strip()
    if not name:
        return None, None, []
    rows = repo.find_exam_majors_for_school(
        examination_dataset_id, university_code, major_substring=name
    )
    exact = [r for r in rows if (r.enrollment_major or "").strip() == name]
    if len(exact) == 1:
        r = exact[0]
        return (
            (r.enrollment_major_code or "").strip(),
            (r.enrollment_major or "").strip(),
            [],
        )
    return None, None, rows


def resolve(intent: RecognizedIntent, session: Session) -> QueryResult:
    """
    给定 school/major 名或 university_code/enrollment_major_code 任一形式，
    入口先把名解析为代码，再查考试科目表。

    解析失败的语义分支：
    - 院校多义/未命中 → format_exam_new_intent_no_school（与历史文案一致）
    - 院校命中、专业 0 候选 → _format_miss(reason='not_found')
    - 院校命中、专业 ≥2 候选 → format_exam_major_disambiguation（请用户选/提精确名）
    """
    repo = ZsbDataRepository(session)

    uc = (intent.slots.get("university_code") or "").strip()
    mc = (intent.slots.get("enrollment_major_code") or "").strip()
    school_name = (
        intent.slots.get("school") or intent.slots.get("university_name") or ""
    ).strip()
    major_name = (
        intent.slots.get("major") or intent.slots.get("enrollment_major") or ""
    ).strip()
    un = (intent.slots.get("university_name") or "").strip()
    mn = (intent.slots.get("enrollment_major") or "").strip()

    d = repo.get_dataset_by_key(ZSB_DATASET_EXAMINATION)
    if not d or d.id is None:
        return QueryResult(
            found=False,
            content=_format_miss(session, resolved={"_reason": "no_dataset"}),
        )

    if not uc:
        if school_name:
            r_uc, r_un = _resolve_university_code(repo, school_name)
            if r_uc:
                uc = r_uc
                un = un or r_un or ""
            else:
                return QueryResult(
                    found=False,
                    content=format_exam_new_intent_no_school(
                        school_name, "https://zsb.hneao.cn/ks/", None
                    ),
                )
        else:
            return QueryResult(
                found=False,
                content=format_exam_new_intent_no_school(
                    school_name, "https://zsb.hneao.cn/ks/", None
                ),
            )

    if not mc:
        if major_name:
            r_mc, r_mn, candidates = _resolve_major_code(repo, d.id, uc, major_name)
            if r_mc:
                mc = r_mc
                mn = mn or r_mn or ""
            elif not candidates:
                return QueryResult(
                    found=False,
                    content=_format_miss(
                        session,
                        resolved={
                            "_reason": "not_found",
                            "university_name": un,
                            "university_code": uc,
                            "enrollment_major": major_name,
                            "enrollment_major_code": "",
                        },
                    ),
                )
            else:
                url = d.user_self_service_url or "https://zsb.hneao.cn/ks/"
                howto = d.user_howto_steps
                return QueryResult(
                    found=False,
                    content=format_exam_major_disambiguation(
                        un or school_name, candidates, url, howto
                    ),
                )
        else:
            # school 已解析、major 为空：列出该校全部招生专业
            majors = repo.find_exam_majors_for_school(d.id, uc, major_substring=None)
            if majors:
                url = d.user_self_service_url or "https://zsb.hneao.cn/ks/"
                howto = d.user_howto_steps
                latest = repo.get_latest_ingest_run(d.id, ok_only=True)
                data_as_of = (
                    latest.fetched_at.strftime("%Y-%m-%d %H:%M:%S")
                    if latest and latest.fetched_at
                    else None
                )
                return QueryResult(
                    found=True,
                    content=build_school_majors_list_reply(
                        un or school_name,
                        uc,
                        majors,
                        url,
                        howto,
                        data_as_of=data_as_of,
                    ),
                    sources=[
                        {
                            "title": "各招生专业考试科目",
                            "source_type": "structured",
                            "url": url,
                        }
                    ],
                    source_meta={"url": url, "howto": howto},
                )
            return QueryResult(
                found=False,
                content=_format_miss(
                    session,
                    resolved={
                        "_reason": "not_found",
                        "university_name": un,
                        "university_code": uc,
                        "enrollment_major": "",
                        "enrollment_major_code": "",
                    },
                ),
            )

    if repo.count_exam_rows(d.id) == 0:
        return QueryResult(
            found=False,
            content=_format_miss(
                session,
                resolved={
                    "_reason": "empty",
                    "university_name": un,
                    "university_code": uc,
                    "enrollment_major": mn,
                    "enrollment_major_code": mc,
                },
            ),
        )

    row = repo.get_exam_row(d.id, uc, mc)
    if not row:
        return QueryResult(
            found=False,
            content=_format_miss(
                session,
                resolved={
                    "_reason": "not_found",
                    "university_name": un,
                    "university_code": uc,
                    "enrollment_major": mn,
                    "enrollment_major_code": mc,
                },
            ),
        )

    # 命中的数据格式化
    svo = row.subjects
    parts: List[str] = []
    for vo in svo or []:
        if isinstance(vo, dict):
            lab = str(vo.get("subject", "")).strip()
            name = str(vo.get("subjectName", "")).strip()
            if lab and name:
                parts.append(f"{lab}：{name}")
            elif name:
                parts.append(name)
            elif lab:
                parts.append(lab)
    line = "；".join(parts) if parts else (json.dumps(row.subjects, ensure_ascii=False) if row.subjects else "—")

    last_sync = ""
    run = repo.get_latest_ingest_run(d.id, ok_only=True)
    if run and run.fetched_at:
        last_sync = run.fetched_at.strftime("%Y-%m-%d %H:%M") + " UTC"

    payload: Dict[str, Any] = {
        "university_name": row.university_name,
        "university_code": row.university_code,
        "enrollment_major": row.enrollment_major,
        "enrollment_major_code": row.enrollment_major_code,
        "examination_subjects": line,
        "data_as_of": last_sync or "—",
    }
    answer = build_exam_hit_reply(payload)
    url = d.user_self_service_url
    return QueryResult(
        found=True,
        content=answer,
        sources=[{"title": "各招生专业考试科目", "source_type": "structured", "url": url}],
        source_meta={"url": url, "howto": d.user_howto_steps},
    )
