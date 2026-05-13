"""
结构化查询类用户可见文案：与数据层解耦，供 dialog_routing / 仓储查表复用。
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any, List, Optional

from config.app import ZSB_DEFAULT_SELF_SERVICE_URL
from repositories.zsb_data_repo import ZSB_DATASET_ENROLLMENT
from services.domain.zsb.query_profiles import get_structured_query_profile


def default_platform_url() -> str:
    return ZSB_DEFAULT_SELF_SERVICE_URL or "https://zsb.hneao.cn/ks/"


def append_platform_block(url: str, howto: Optional[str]) -> str:
    u = (url or "").strip() or default_platform_url()
    parts: List[str] = [f"省专升本信息平台：{u}"]
    if howto:
        parts.append(f"查询提示：{howto}")
    return "\n\n".join(parts)


def clip_user_snippet(text: str, max_len: int = 80) -> str:
    s = (text or "").strip()
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"


class StructuredQueryKind(str, Enum):
    """查询子类（供文案分支与文档用，非持久化）。"""

    EXAM_SUBJECTS = "exam_subjects"
    KEY_SCHEDULE = "key_schedule"
    ENROLLMENT_SCHOOLS = "enrollment_schools"
    ZYDK = "zydk"


# --- 专科 / 本科口径（院校未入招生表时） ---

_VOC_RE = re.compile(
    r"(高等专科学校|职业技术学院(?!学)|职业学院(?!学)|高等专科(?!生))"
)


def vocational_like_hint(user_text: str) -> bool:
    """
    是否像高职/专科校名（非职业本科、职业技术大学）。
    仅作提示用；与 collect_school_mentions 解耦。
    """
    t = (user_text or "").strip()
    if not t:
        return False
    if "职业技术大学" in t:
        return False
    if t.endswith("职业大学") and "职业" in t:
        return False
    if _VOC_RE.search(t) or "高等专科" in t:
        return True
    return False


# --- 考试科目 ---

def format_exam_pending_no_school(
    user_text: str, platform_url: str, howto: Optional[str] = None
) -> str:
    """挂起第二槽；未能解析本科招生院校码。"""
    snip = clip_user_snippet(user_text, 100)
    body_lines: List[str] = [
        "未将您提供的信息与省平台本科招生院校表唯一对应。",
    ]
    if snip:
        body_lines.append(f"您输入的片段：「{snip}」")
    if vocational_like_hint(user_text):
        body_lines.append(
            "若您填的是专科就读学校（高职等），请改发准备报考的本科学校"
            "全称或院校代码。"
        )
    body_lines.append(
        "请补充：本科招生院校（全称或代码）+ 专升本招生专业（与当年目录一致）。"
    )
    body = "\n".join(body_lines)
    return f"{body}\n\n{append_platform_block(platform_url, howto)}"


def format_exam_new_intent_no_school(
    user_text: str, platform_url: str, howto: Optional[str] = None
) -> str:
    """首轮问考试科目，同轮未解出院校。"""
    snip = clip_user_snippet(user_text, 100)
    body_lines: List[str] = [
        "未能从省平台本科招生院校表解析出唯一院校。",
    ]
    if snip and len(snip) > 3:
        body_lines.append(f"您的问题片段：「{snip}」")
    if vocational_like_hint(user_text):
        body_lines.append(
            "若您打算用专科就读学校名称查询，请改为提供目标本科学校与该校专升本招生专业；"
            "或先通过省平台「专本对应」栏目确认可报方向。"
        )
    body_lines.append(
        "请发送：本科招生院校全称（或院校代码）+ 专升本招生专业（与当年公布名称一致）。"
    )
    body = "\n".join(body_lines)
    return f"{body}\n\n{append_platform_block(platform_url, howto)}"


def build_exam_hit_reply(p: dict) -> str:
    return (
        f"院校：{p.get('university_name', '')}（{p.get('university_code', '')}）\n"
        f"招生专业：{p.get('enrollment_major', '')}（{p.get('enrollment_major_code', '')}）\n"
        f"考试科目：{p.get('examination_subjects', '—')}\n\n"
        f"数据同步于：{p.get('data_as_of', '—')}\n"
        "请以省平台及招生院校当年公示为准。"
    )


def format_exam_major_disambiguation(
    school_name: str,
    candidates: List[Any],
    platform_url: str,
    howto: Optional[str] = None,
    *,
    max_show: int = 8,
) -> str:
    """该校在本地表内匹配到 ≥2 条招生专业，列出候选请用户选；超过 max_show 则只展示前若干条并请求更精确名字。"""
    rows = list(candidates or [])
    total = len(rows)
    show = rows if total <= max_show else rows[:max_show]
    items: List[str] = []
    for r in show:
        name = (getattr(r, "enrollment_major", None) or "").strip()
        code = (getattr(r, "enrollment_major_code", None) or "").strip()
        if name and code:
            items.append(f"- {name}（{code}）")
        elif name:
            items.append(f"- {name}")
    head = f"在「{school_name}」的招生专业中匹配到 {total} 条候选，请确认您想查的是哪一条："
    extra = ""
    if total > max_show:
        extra = (
            f"\n（仅展示前 {len(show)} 条，"
            "结果较多请提供更精确的招生专业名称或专业代码。）"
        )
    body = "\n".join(items) if items else "（无可展示的候选名称。）"
    return f"{head}\n{body}{extra}\n\n{append_platform_block(platform_url, howto)}"


def build_school_majors_list_reply(
    school_name: str,
    university_code: str,
    majors: List[Any],
    platform_url: str,
    howto: Optional[str] = None,
    *,
    data_as_of: Optional[str] = None,
    max_show: int = 20,
) -> str:
    """仅传 school 时：列出该校全部招生专业（去重后）。"""
    seen: set = set()
    items: List[str] = []
    for r in majors or []:
        name = (getattr(r, "enrollment_major", None) or "").strip()
        code = (getattr(r, "enrollment_major_code", None) or "").strip()
        key = f"{name}|{code}"
        if name and key not in seen:
            seen.add(key)
            if code:
                items.append(f"- {name}（{code}）")
            else:
                items.append(f"- {name}")
        if len(items) >= max_show:
            break

    total_unique = len(seen)
    head = (
        f"{school_name}（{university_code}）"
        f"在本地已同步数据中有以下专升本招生专业（共 {total_unique} 个）："
    )
    body = "\n".join(items) if items else "（无可展示的专业名称。）"

    extra = ""
    if len(items) < total_unique:
        extra = f"\n（仅展示前 {len(items)} 个，其余请在省平台查看。）"

    data_line = ""
    if (data_as_of or "").strip():
        data_line = f"\n\n数据同步时间：{data_as_of.strip()}"

    return (
        f"{head}\n{body}{extra}{data_line}\n\n"
        "如需查询某一专业的考试科目，请发送：院校 + 专业名称。\n\n"
        f"{append_platform_block(platform_url, howto)}"
    )


# --- 关键日程 ---

def format_schedule_success(
    line_items: List[str],
    platform_url: str,
    howto: Optional[str] = None,
    *,
    user_hint_snippet: str = "",
) -> str:
    intro = "关键日程如下（以官方公告为准）："
    if (user_hint_snippet or "").strip():
        intro += f"\n问题片段：「{clip_user_snippet(user_hint_snippet, 40)}」"
    body = "\n".join(line_items)
    return (
        f"{intro}\n\n{body}\n\n"
        f"{append_platform_block(platform_url, howto)}"
    )


def format_schedule_no_local_data(
    reason: str,
    platform_url: str,
    howto: Optional[str] = None,
) -> str:
    """
    reason: no_dataset | no_rows
    """
    if reason == "no_dataset":
        head = "未配置关键日程类本地数据集，暂无结构化日程可展示。"
    else:
        head = (
            "已配置关键日程，但本地表内无日程行，无法据此列出各阶段时间；"
            "这不是断言「没有日程」，仅表示本地无数据。"
        )
    return f"{head}\n\n{append_platform_block(platform_url, howto)}"


# --- 招生院校 ---

def _enrollment_policy_reference(policy_reference: Optional[str]) -> str:
    p = (policy_reference or "").strip()
    if p:
        return p
    return (get_structured_query_profile(ZSB_DATASET_ENROLLMENT).citation or "").strip()


def format_enrollment_success(
    rows: List[Any],
    platform_url: str,
    howto: Optional[str] = None,
    *,
    policy_reference: Optional[str] = None,
    list_max_items: Optional[int] = None,
    data_as_of: Optional[str] = None,
) -> str:
    n = len(rows or [])
    if list_max_items is not None:
        try:
            limit = int(list_max_items)
        except (TypeError, ValueError):
            limit = 0
    else:
        limit = get_structured_query_profile(ZSB_DATASET_ENROLLMENT).list_max_items
    display_rows = rows if limit <= 0 else rows[:limit]
    items: List[str] = []
    for r in display_rows:
        code = (getattr(r, "university_code", None) or "").strip()
        name = (getattr(r, "university_name", None) or "").strip() or "（未命名）"
        if code:
            items.append(f"- {code} {name}")
        else:
            items.append(f"- {name}")

    extra = ""
    if limit > 0 and n > len(display_rows):
        extra = f"\n（其余 {n - len(display_rows)} 所请在省平台查看）"

    data_line = ""
    if (data_as_of or "").strip():
        data_line = f"\n\n数据同步时间：{data_as_of.strip()}"

    policy = _enrollment_policy_reference(policy_reference)
    return (
        f"已同步招生院校名单，共 {n} 所（本地结构化表）。\n\n"
        f"政策依据：{policy}\n\n"
        "名单数据与省平台公开接口同步，招生简章与外链以省平台及各校当年公示为准。"
        f"{data_line}\n\n"
        + "\n".join(items)
        + f"{extra}\n\n"
        + append_platform_block(platform_url, howto)
    )


def format_enrollment_no_local_data(
    platform_url: str,
    howto: Optional[str] = None,
    *,
    policy_reference: Optional[str] = None,
) -> str:
    policy = _enrollment_policy_reference(policy_reference)
    return (
        "未在本地拉到招生院校名单行，或表为空；"
        "不表示全省没有学校招生，仅表明白名单未同步到本助手。\n\n"
        f"政策依据：{policy}\n\n"
        f"{append_platform_block(platform_url, howto)}"
    )


def format_enrollment_school_hit(
    school_name: str,
    university_code: str,
    platform_url: str,
    howto: Optional[str] = None,
    *,
    data_as_of: Optional[str] = None,
) -> str:
    """单个院校确认：该院校在招生名单中。"""
    data_line = ""
    if (data_as_of or "").strip():
        data_line = f"\n\n数据同步时间：{data_as_of.strip()}"
    return (
        f"{school_name}（{university_code}）在湖南省专升本招生院校名单中。"
        f"{data_line}\n\n"
        "招生简章、专业目录与考试科目以省平台及各校当年公示为准。\n\n"
        f"{append_platform_block(platform_url, howto)}"
    )


def format_enrollment_school_miss(
    school_name: str,
    platform_url: str,
    howto: Optional[str] = None,
) -> str:
    """单个院校未找到：用户指定的院校不在本地招生名单中。"""
    return (
        f"在已同步的招生院校名单中，未找到「{school_name}」。\n\n"
        "请以省平台及各校当年公示为准。\n\n"
        f"{append_platform_block(platform_url, howto)}"
    )


# --- 免试竞赛 ---

def format_competition_exemption_platform_only(
    platform_url: str, howto: Optional[str] = None
) -> str:
    return (
        "免试竞赛赛项与专科专业类的对应关系来自"
        "《湖南省2026年普通高等学校专升本考试招生工作实施方案》附件4，"
        "您可通过湖南省普通高等学校专升本信息管理平台查看完整内容。\n\n"
        f"{append_platform_block(platform_url, howto)}"
    )


def format_competition_exemption_hits(
    rows: List[Any],
    query_hint: str,
    query_mode: str,
    platform_url: str,
    howto: Optional[str] = None,
    data_as_of: Optional[str] = None,
    *,
    list_max_items: int = 40,
) -> str:
    """按查询模式展示免试竞赛对应关系结果。

    query_mode:
        by_competition — 用户给的是赛项名，列出对应专科专业类
        by_major       — 用户给的是专业类名，列出可参赛项
    """
    hint_display = (query_hint or "").strip() or "该关键词"
    lines: List[str] = []

    if query_mode == "by_competition":
        head = (
            f"赛项「{hint_display}」对应的专科专业类如下：\n\n"
        )
        seen = set()
        for r in rows or []:
            code = (getattr(r, "major_category_code", None) or "").strip()
            name = (getattr(r, "major_category_name", None) or "").strip()
            key = f"{code}|{name}"
            if name and key not in seen:
                seen.add(key)
                lines.append(f"- {code} {name}" if code else f"- {name}")
            if len(lines) >= list_max_items:
                break
        policy_note = (
            "\n\n"
            "如果您的专科专业属于上述专业类之一，"
            "且在校期间获得该赛项的省一等奖（金奖）或国赛一/二/三等奖（金/银/铜奖）等规定奖项，"
            "可以报考「竞赛免试计划」。"
            "填报志愿时，如获奖赛项能对应本科专业，须填报赛项所对应的专业才能享受免试政策；"
            "如不能对应，选择您专科专业所对应的本科专业才能享受免试政策。"
        )
    else:
        head = (
            f"「{hint_display}」专业类可参加的免试竞赛赛项如下：\n\n"
        )
        seen = set()
        for r in rows or []:
            num = getattr(r, "competition_number", 0)
            name = (getattr(r, "competition_name", None) or "").strip()
            cat = (getattr(r, "competition_category", None) or "").strip()
            key = f"{num}|{name}"
            if name and key not in seen:
                seen.add(key)
                cat_label = f"（{cat}）" if cat else ""
                lines.append(f"- {num}. {name}{cat_label}")
            if len(lines) >= list_max_items:
                break
        policy_note = (
            "\n\n"
            "该专业类考生在校期间获得上述赛项规定奖项"
            "（省一等奖/金奖或国赛一/二/三等奖等），"
            "可申请「竞赛免试计划」。"
        )

    body = "\n".join(lines) if lines else "（无匹配记录；请换关键词查询。）"
    extra = ""
    if data_as_of:
        extra = f"\n\n*本地表同步时间*：{data_as_of}"

    return f"{head}{body}{policy_note}{extra}\n\n{append_platform_block(platform_url, howto)}"


def format_competition_exemption_cross(
    competition_hint: str,
    major_hint: str,
    rows: List[Any],
    matched: bool,
    url: str,
    howto: Optional[str] = None,
    data_as_of: Optional[str] = None,
    *,
    list_max_items: int = 40,
) -> str:
    """交叉验证输出：用户同时给了赛项名和专业名。"""
    comp = (competition_hint or "").strip()
    major = (major_hint or "").strip()

    if matched:
        head = (
            f"赛项「{comp}」对应的专科专业类包含「{major}」相关专业类。\n\n"
            "如果您的专科专业确属上述专业类，"
            "且在校期间获得该赛项规定奖项"
            "（如全省职业院校技能竞赛一等奖/金奖，"
            "或全国职业院校技能大赛一/二/三等奖/金/银/铜奖等），"
            f"**可以走竞赛免试计划**。"
        )
    else:
        head = (
            f"根据本地已同步的附件4数据，赛项「{comp}」对应的专科专业类中"
            f"未直接包含「{major}」。\n\n"
            "建议您：\n"
            '1. 核对赛项名称是否准确（如"软件测试"而非"软件测评"）；\n'
            "2. 确认自己的专科专业所属的专业类代码和名称；\n"
            "3. 如仍有疑问，请查阅省平台公布的完整附件4。"
        )

    # 列出赛项对应的专业类（节选），供用户核对
    seen = set()
    lines: List[str] = []
    for r in rows or []:
        code = (getattr(r, "major_category_code", None) or "").strip()
        name = (getattr(r, "major_category_name", None) or "").strip()
        key = f"{code}|{name}"
        if name and key not in seen:
            seen.add(key)
            lines.append(f"- {code} {name}" if code else f"- {name}")
        if len(lines) >= list_max_items:
            break

    detail = ""
    if lines:
        detail = (
            f"\n\n赛项「{comp}」在附件4中对应的专科专业类（节选）：\n"
            + "\n".join(lines)
        )

    extra = ""
    if data_as_of:
        extra = f"\n\n*本地表同步时间*：{data_as_of}"

    policy_tail = ""
    if matched:
        policy_tail = (
            "\n\n"
            "**填报志愿注意**：如获奖赛项能对应本科专业，"
            "须填报赛项所对应的专业才能享受免试政策；"
            "如不能对应，选择您专科专业所对应的本科专业才能享受免试政策。"
        )

    return f"{head}{detail}{policy_tail}{extra}\n\n{append_platform_block(url, howto)}"


# --- 专本对应 ---

def format_zydk_platform_only(
    platform_url: str, howto: Optional[str] = None
) -> str:
    return (
        "专科专业与可报考本科专业的对照关系随年度与个人资格变化，"
        "不在本地给出可核对的对照表全文。\n\n"
        "请在湖南省普通高等学校专升本信息管理平台中，按本人条件与当年目录完成检索、核对。\n\n"
        f"{append_platform_block(platform_url, howto)}"
    )


def format_zydk_hits(
    rows: List[Any],
    zkzy_hint: str,
    platform_url: str,
    howto: Optional[str] = None,
    data_as_of: Optional[str] = None,
    *,
    list_max_items: int = 20,
) -> str:
    """
    本地有 zydk 行时：去重列本科专业（bkzy），并保留省平台核对提示。
    list_max_items：去重后最多展示条数，须与检索 limit 及 YAML 中 hneao_zydk 配置一致。
    """
    hint = (zkzy_hint or "").strip() or "该专科"
    head = (
        f"在本地已同步的「专本专业对应关系」中，与「{hint}」相关的本科招生专业（去重后节选）"
        f"见下列。最终可报范围、院校面向与计划数以省平台及个人当年资格为准；下列仅供快捷参考。"
        "\n\n"
    )
    seen = set()
    lines: List[str] = []
    for r in rows or []:
        bk = (getattr(r, "bkzy", None) or "").strip()
        if bk and bk not in seen:
            seen.add(bk)
            lines.append(f"- {bk}")
        if len(lines) >= list_max_items:
            break
    body = "\n".join(lines) if lines else "（无匹配行；请换关键词或上省平台检索。）"
    extra = ""
    if data_as_of:
        extra = f"\n\n*本地表同步时间*：{data_as_of}"
    return f"{head}{body}{extra}\n\n{append_platform_block(platform_url, howto)}"
