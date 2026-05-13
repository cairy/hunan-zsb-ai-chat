"""按问句类型从政策/日程/考试科目文档中截取最相关段落。"""

import re
from typing import List, Optional

from services.core.rag.signals import (
    TIME_QUERY_HINTS,
    is_eligibility_focus_query,
    is_exam_subjects_focus_query,
)

from .reorder import _is_operational_fee_payment_howto_query

_EXAM_SUBJECTS_VAGUE_SAMPLE_ROWS = 4
_EXAM_SUBJECTS_NAMED_SAMPLE_ROWS = 14


def _eligibility_query_asks_special_tracks(query: Optional[str]) -> bool:
    """用户是否明确问到免试/退役/立功等专项（此类可放宽摘录范围，不单截「二、」）。"""
    if not query:
        return False
    for k in (
        "退役",
        "士兵",
        "免试",
        "立功",
        "三等功",
        "竞赛",
        "获奖",
    ):
        if k in query:
            return True
    return False


def _exam_subjects_user_named_school_or_major_code(query: str) -> bool:
    """启发式：用户是否指向某一院校/专业（可多给几行表）；泛问「各招生专业…」一般为 False。"""
    if not query:
        return False
    if re.search(r"\d{5,6}[A-Za-z]?", query):
        return True
    if not re.search(r"[\u4e00-\u9fa5]{2,12}(大学|学院|职业大学)", query):
        return False
    for vague in (
        "普通高校",
        "普通高等学校",
        "招生院校",
        "本科院校",
        "各院校",
        "各招生专业",
        "所有院校",
        "全省",
    ):
        if vague in query:
            return False
    return True


def _cap_exam_subject_table_to_sample_rows(
    body: str, doc_title: str, query: Optional[str]
) -> str:
    """
    《各招生专业考试科目》表：RAG 不得塞进整表。保留表头 + 少量数据行供核对格式与引导上平台。
    """
    if not body or not query or not is_exam_subjects_focus_query(query):
        return body
    if "考试科目" not in (doc_title or ""):
        return body
    if "## 全量科目一览表" not in body and "| 院校代码 |" not in body[:500]:
        return body

    max_rows = (
        _EXAM_SUBJECTS_NAMED_SAMPLE_ROWS
        if _exam_subjects_user_named_school_or_major_code(query)
        else _EXAM_SUBJECTS_VAGUE_SAMPLE_ROWS
    )
    lines = body.splitlines()
    sep_idx = None
    for i, line in enumerate(lines):
        if line.strip().startswith("|") and "---" in line:
            sep_idx = i
            break
    if sep_idx is None:
        return body[:800] + ("…" if len(body) > 800 else "")

    head = lines[: sep_idx + 1]
    rest = lines[sep_idx + 1 :]
    data_lines: List[str] = []
    for line in rest:
        s = line.strip()
        if not s:
            break
        if s.startswith("|"):
            data_lines.append(line)
            if len(data_lines) >= max_rows:
                break
        else:
            break

    note = (
        "（摘录仅含表中部分行，作格式与科目表述说明；完整名单请登录湖南省专升本考试信息管理平台按院校与招生专业查询。）"
    )
    return "\n".join(head + data_lines) + "\n\n" + note


def _focus_eligibility_excerpt(
    body: str, doc_title: str, query: Optional[str], max_chars: int
) -> str:
    """资格类：从《实施方案》「招生对象」等章节起截取，避免序言占满配额。"""
    if not body or max_chars < 120:
        return body
    if not is_eligibility_focus_query(query or ""):
        return body
    title = doc_title or ""
    if "实施方案" not in title and "招生工作" not in title:
        return body
    for needle in ("## 二、招生对象", "## 二、 招生对象", "## 二、招生对象\n"):
        idx = body.find(needle)
        if idx >= 0:
            body = body[idx:]
            break
    else:
        idx = body.find("## 二、")
        if idx >= 0:
            body = body[idx:]
    # 泛问条件时：若同一 chunk 含「二、」后紧接「三、」等，截断可减少 **单块摘录** 带入后续章节；
    # 政策条文分属不同段落时主要靠提示词「跨摘录禁止合并」，而非本节逻辑。
    if not _eligibility_query_asks_special_tracks(query):
        for stop in ("\n## 三、", "\n## 三 "):
            cut = body.find(stop)
            if cut > 0:
                body = body[:cut].rstrip()
                break
    else:
        # 用户明确问到免试/退役/竞赛等专项时，优先锚定到专项条款
        # 避免「## 二、招生对象」的冗长内容挤占预算，确保竞赛免试条件可见
        for special_anchor in ("### （二）免试计划", "###（二）免试计划"):
            idx = body.find(special_anchor)
            if idx >= 0:
                body = body[idx:]
                break
    if len(body) > max_chars:
        return body[: max_chars - 1].rstrip() + "…"
    return body


def _focus_examination_subjects_table_excerpt(
    body: str, doc_title: str, query: Optional[str], max_chars: int
) -> str:
    """
    《各招生专业考试科目》文档往往前几屏是院校目录，向量首块常不含「全量科目一览表」，
    在组装 Prompt 时尽量从表头起截取，让模型看到的是真实科目列而非元数据。
    """
    if not body or max_chars < 200:
        return body
    if not query or not is_exam_subjects_focus_query(query):
        return body
    if "考试科目" not in (doc_title or ""):
        return body
    markers = ("## 全量科目一览表", "| 院校代码 |", "| 院校代码|")
    start = -1
    for m in markers:
        idx = body.find(m)
        if idx >= 0 and (start < 0 or idx < start):
            start = idx
    if start <= 0:
        return body
    body = body[start:]
    if len(body) > max_chars:
        return body[: max_chars - 1].rstrip() + "…"
    return body


def _focus_schedule_excerpt(
    body: str, doc_title: str, query: Optional[str], max_chars: int
) -> str:
    """
    日程类文档：从「日程总表」或与问题相关的小节起截取，避免元数据与blockquote占满预算。
    """
    if not body or max_chars < 80:
        return body
    title = doc_title or ""
    if "日程" not in title and "关键日程" not in title:
        return body
    q = query or ""
    if is_eligibility_focus_query(q):
        return body
    if is_exam_subjects_focus_query(q):
        return body
    if _is_operational_fee_payment_howto_query(q):
        return body
    if not any(h in q for h in TIME_QUERY_HINTS):
        return body

    markers: List[str] = []
    if any(x in q for x in ("报名", "注册", "bm")):
        markers.append("## 日程总表")
        markers.append("### 1. 报名注册")
    markers.extend(["## 日程总表", "## 分项说明"])

    start = -1
    for m in markers:
        idx = body.find(m)
        if idx >= 0 and (start < 0 or idx < start):
            start = idx

    if start > 0:
        body = body[start:]
    elif start < 0:
        tb = body.find("| 阶段代码 |")
        if tb >= 0:
            body = body[max(0, tb - 20) :]

    if len(body) > max_chars:
        return body[: max_chars - 1].rstrip() + "…"
    return body
