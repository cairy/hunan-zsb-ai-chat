"""
从省平台公开 HTTP 拉取后，经 `get_db_session` 写入 `DATABASE_URL` 对应库中的 `zsb_*` 表。
不替代 `fetch_*.md` 生成；RAG 仍用既有文档索引。
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from typing import Any, Dict, List, Tuple

from services.infra.database import get_db_session
from repositories.zsb_data_repo import (
    ZsbDataRepository,
    ZSB_DATASET_ENROLLMENT,
    ZSB_DATASET_EXAMINATION,
    ZSB_DATASET_SCHEDULE,
    ZSB_DATASET_ZYDK,
    ensure_default_datasets,
    DEFAULT_HNEAO_KS_BASE,
)

# 与 scripts 中 URL 一致
URL_ENROLLMENT = "https://zsb.hneao.cn/api/business/getEnrollmentSchools"
URL_EXAM = "https://zsb.hneao.cn/api/business/getExaminationSubjectsList"
URL_SCHEDULE = "https://zsb.hneao.cn/api/commonProblem/getKeySchedule"
URL_ZYDK = "https://zsb.hneao.cn/api/zydk/list"


def _get_json(
    url: str, verify_ssl: bool, timeout: int, user_agent: str = "zsb_ingest/1.0"
) -> Dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": user_agent},
        method="GET",
    )
    context = None if verify_ssl else ssl._create_unverified_context()
    with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def _zydk_fetch_all(
    page_size: int, verify_ssl: bool, timeout: int
) -> Tuple[int, List[Dict[str, Any]]]:
    from urllib.parse import urlencode

    def page(num: int) -> Dict[str, Any]:
        q = urlencode({"pageNum": str(num), "pageSize": str(page_size)})
        return _get_json(
            f"{URL_ZYDK}?{q}", verify_ssl, timeout, user_agent="zsb_ingest_zydk/1.0"
        )

    first = page(1)
    code = first.get("code")
    if code not in (0, None, 200) and code is not None:
        raise RuntimeError(f"zydk code={code!r} msg={first.get('msg')!r}")
    total = int(first.get("total", 0))
    rows: List[Dict[str, Any]] = list(first.get("rows") or [])
    p = 2
    while len(rows) < total and p < 5000:
        chunk = page(p)
        part = chunk.get("rows") or []
        if not part:
            break
        rows.extend(part)
        p += 1
        if len(part) < page_size:
            break
    return total, rows


def sync_enrollment(verify_ssl: bool = True, timeout: int = 60) -> int:
    with get_db_session() as session:
        ensure_default_datasets(session, default_base=DEFAULT_HNEAO_KS_BASE)
        d = ZsbDataRepository(session).get_dataset_by_key(ZSB_DATASET_ENROLLMENT)
        assert d is not None
        p = _get_json(URL_ENROLLMENT, verify_ssl, timeout)
        if p.get("code") not in (200, 0, None) and p.get("code") is not None:
            raise RuntimeError(p.get("msg", "enrollment error"))
        rows = list(p.get("data") or [])
        r = ZsbDataRepository(session)
        r.replace_enrollment_schools(
            d.id, rows, note=URL_ENROLLMENT  # internal note only
        )
        return len(rows)


def sync_examination(verify_ssl: bool = True, timeout: int = 120) -> int:
    with get_db_session() as session:
        ensure_default_datasets(session, default_base=DEFAULT_HNEAO_KS_BASE)
        d = ZsbDataRepository(session).get_dataset_by_key(ZSB_DATASET_EXAMINATION)
        assert d is not None
        p = _get_json(URL_EXAM, verify_ssl, timeout)
        if p.get("code") not in (200, 0, None) and p.get("code") is not None:
            raise RuntimeError(p.get("msg", "examination error"))
        data = p.get("data") or {}
        n = data.get("examinationSubjectsVOList")
        nlist = list(n) if n else []
        r = ZsbDataRepository(session)
        r.replace_examination_majors(
            d.id, data, note=URL_EXAM
        )
        return len(nlist)


def sync_schedule(verify_ssl: bool = True, timeout: int = 60) -> int:
    with get_db_session() as session:
        ensure_default_datasets(session, default_base=DEFAULT_HNEAO_KS_BASE)
        d = ZsbDataRepository(session).get_dataset_by_key(ZSB_DATASET_SCHEDULE)
        assert d is not None
        p = _get_json(URL_SCHEDULE, verify_ssl, timeout)
        if p.get("code") not in (200, 0, None) and p.get("code") is not None:
            raise RuntimeError(p.get("msg", "schedule error"))
        rows = list(p.get("data") or [])
        r = ZsbDataRepository(session)
        r.replace_schedule(d.id, rows, note=URL_SCHEDULE)
        return len(rows)


def sync_zydk(
    verify_ssl: bool = True, timeout: int = 120, page_size: int = 500
) -> int:
    with get_db_session() as session:
        ensure_default_datasets(session, default_base=DEFAULT_HNEAO_KS_BASE)
        d = ZsbDataRepository(session).get_dataset_by_key(ZSB_DATASET_ZYDK)
        assert d is not None
        _total, rows = _zydk_fetch_all(min(500, page_size), verify_ssl, timeout)
        r = ZsbDataRepository(session)
        r.replace_zydk(d.id, rows, note=URL_ZYDK)
        return len(rows)


def run_sync_by_target(target: str, *, verify_ssl: bool = True) -> None:
    """
    按 target 名执行一路或全量同步；供 CLI 与管理端后台任务复用。

    :param target: all | enrollment | examination | schedule | zydk
    :raises ValueError: 不支持的 target
    """
    t = (target or "all").strip().lower()
    if t == "all":
        sync_enrollment(verify_ssl=verify_ssl)
        sync_examination(verify_ssl=verify_ssl)
        sync_schedule(verify_ssl=verify_ssl)
        sync_zydk(verify_ssl=verify_ssl)
        return
    one = {
        "enrollment": sync_enrollment,
        "examination": sync_examination,
        "schedule": sync_schedule,
        "zydk": sync_zydk,
    }
    if t not in one:
        raise ValueError(
            f"不支持的 target: {target!r}，"
            f"需为 {', '.join(['all', *one])}"
        )
    one[t](verify_ssl=verify_ssl)
