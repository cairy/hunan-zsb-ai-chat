#!/usr/bin/env python3
"""
从湖南省教育考试院专升本「各招生专业考试科目」接口拉取数据，生成 Markdown 知识文档。

数据来源：https://zsb.hneao.cn/api/business/getExaminationSubjectsList
字段含义（接口返回）：
  data.year                       数据年度（如 2026）
  data.examinationSubjectsVOList  列表项：
    universityCode / universityName     院校代码、名称
    enrollmentMajorCode / enrollmentMajor 招生本科专业代码、名称
    subjectVOS[]                        考试科目行：
      subject       科目标识（如「科目一」）
      subjectName   科目名称（如「大学英语」）

用法：
  cd backend && python scripts/fetch_examination_subjects_markdown.py -o data/zsb_examination_subjects.md

若本机 HTTPS 证书校验失败：  --no-verify-ssl
"""

from __future__ import annotations

import argparse
import json
import ssl
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

BASE_URL = "https://zsb.hneao.cn/api/business/getExaminationSubjectsList"


def fetch_json(verify_ssl: bool, timeout: int = 120) -> Dict[str, Any]:
    req = urllib.request.Request(
        BASE_URL,
        headers={
            "Accept": "application/json",
            "User-Agent": "fetch_examination_subjects_markdown/1.0 (+https://github.com)",
        },
        method="GET",
    )
    context = None if verify_ssl else ssl._create_unverified_context()
    with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def escape_md_cell(text: str) -> str:
    if not text:
        return ""
    s = str(text).replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\n", "<br>")
    s = s.replace("|", "｜")
    return s.strip()


def format_subjects(subject_vos: List[Dict[str, Any]]) -> str:
    """将 subjectVOS 转为易检索的一句话（分号分隔）。"""
    parts: List[str] = []
    for vo in subject_vos or []:
        lab = str(vo.get("subject") or "").strip()
        name = str(vo.get("subjectName") or "").strip()
        if lab and name:
            parts.append(f"{lab}：{name}")
        elif name:
            parts.append(name)
        elif lab:
            parts.append(lab)
    return "；".join(parts) if parts else "—"


def group_by_university(
    rows: List[Dict[str, Any]],
) -> List[Tuple[str, str, List[Dict[str, Any]]]]:
    """返回 [(universityCode, universityName, [majors...]), ...]，按代码排序。"""
    buckets: Dict[str, Tuple[str, List[Dict[str, Any]]]] = {}
    for r in rows:
        code = str(r.get("universityCode") or "").strip()
        name = str(r.get("universityName") or "").strip()
        if not code:
            continue
        if code not in buckets:
            buckets[code] = (name, [r])
        else:
            buckets[code][1].append(r)

    def sort_key(c: str):
        try:
            return (0, int(c))
        except ValueError:
            return (1, c)

    out: List[Tuple[str, str, List[Dict[str, Any]]]] = []
    for code in sorted(buckets.keys(), key=sort_key):
        name, majors = buckets[code]
        majors_sorted = sorted(
            majors,
            key=lambda x: (
                str(x.get("enrollmentMajorCode") or ""),
                str(x.get("enrollmentMajor") or ""),
            ),
        )
        out.append((code, name, majors_sorted))
    return out


def build_markdown(payload: Dict[str, Any], *, source_url: str = BASE_URL) -> str:
    code = payload.get("code")
    msg = payload.get("msg", "")
    if code not in (200, 0, None) and code is not None:
        raise RuntimeError(f"接口异常 code={code!r} msg={msg!r}")

    data = payload.get("data") or {}
    year = str(data.get("year") or "").strip() or "—"
    rows: List[Dict[str, Any]] = list(data.get("examinationSubjectsVOList") or [])
    now = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    grouped = group_by_university(rows)

    lines: List[str] = [
        "---",
        'title: "湖南省专升本各招生专业考试科目（省教育考试院）"',
        f"year: {json.dumps(year, ensure_ascii=False)}",
        f"generated_at: {now}",
        f"source_api: {json.dumps(source_url, ensure_ascii=False)}",
        f"major_row_count: {len(rows)}",
        f"university_count: {len(grouped)}",
        "lang: zh-CN",
        "---",
        "",
        f"# 湖南省普通高校专升本各招生专业考试科目（{year}）",
        "",
        "> **说明**：本文档由官方接口自动生成，仅供复习与知识库检索；考试以当年各院校公布的招生章程与考试大纲为准。",
        "",
        f"> **数据来源**：<{source_url}>  ",
        f"> **数据年度**：{year}  ",
        f"> **生成时间**：{now}  ",
        f"> **接口状态**：{escape_md_cell(str(msg)) if msg else '—'}（code={code}）  ",
        f"> **招生专业条数**：{len(rows)}（涉及 {len(grouped)} 所院校）",
        "",
        "## 院校目录",
        "",
    ]
    for i, (ucode, uname, _) in enumerate(grouped, start=1):
        lines.append(f"{i}. {ucode} {uname}")

    lines.extend(["", "---", ""])

    # 总表（便于全局检索）：行较多但 405 行可接受
    lines.extend(
        [
            "## 全量科目一览表",
            "",
            "| 院校代码 | 院校名称 | 招生专业代码 | 招生专业 | 考试科目 |",
            "| ---: | --- | --- | --- | --- |",
        ]
    )
    for r in sorted(
        rows,
        key=lambda x: (
            str(x.get("universityCode") or ""),
            str(x.get("enrollmentMajorCode") or ""),
        ),
    ):
        cells = [
            escape_md_cell(str(r.get("universityCode", ""))),
            escape_md_cell(str(r.get("universityName", ""))),
            escape_md_cell(str(r.get("enrollmentMajorCode", ""))),
            escape_md_cell(str(r.get("enrollmentMajor", ""))),
            escape_md_cell(format_subjects(r.get("subjectVOS") or [])),
        ]
        lines.append("| " + " | ".join(cells) + " |")

    lines.extend(["", "## 按院校分表", ""])

    for ucode, uname, majors in grouped:
        lines.append(f"### {ucode} {uname}")
        lines.append("")
        lines.append("| 招生专业代码 | 招生专业 | 考试科目 |")
        lines.append("| --- | --- | --- |")
        for r in majors:
            cells = [
                escape_md_cell(str(r.get("enrollmentMajorCode", ""))),
                escape_md_cell(str(r.get("enrollmentMajor", ""))),
                escape_md_cell(format_subjects(r.get("subjectVOS") or [])),
            ]
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="拉取专升本考试科目并生成 Markdown")
    parser.add_argument(
        "-o",
        "--output",
        default="zsb_examination_subjects.md",
        help="输出 .md 路径（默认 zsb_examination_subjects.md）",
    )
    parser.add_argument(
        "--no-verify-ssl",
        action="store_true",
        help="跳过 HTTPS 证书校验",
    )
    args = parser.parse_args()
    verify_ssl = not args.no_verify_ssl

    try:
        payload = fetch_json(verify_ssl=verify_ssl)
    except urllib.error.URLError as e:
        print(f"请求失败: {e}", file=sys.stderr)
        if verify_ssl and "CERTIFICATE_VERIFY_FAILED" in str(e):
            print("提示：可附加 --no-verify-ssl 重试", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"拉取或解析失败: {e}", file=sys.stderr)
        return 1

    try:
        md = build_markdown(payload)
    except Exception as e:
        print(f"生成 Markdown 失败: {e}", file=sys.stderr)
        return 1

    try:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(md)
    except OSError as e:
        print(f"写入失败 {args.output}: {e}", file=sys.stderr)
        return 1

    data = payload.get("data") or {}
    n = len(data.get("examinationSubjectsVOList") or [])
    y = data.get("year", "")
    print(f"已写入 {args.output}（{y} 年度共 {n} 条招生专业）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
