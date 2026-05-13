#!/usr/bin/env python3
"""
从湖南省教育考试院专升本「招生院校」接口拉取数据，生成 Markdown 知识文档。

数据来源：https://zsb.hneao.cn/api/business/getEnrollmentSchools
字段含义（接口返回）：
  universityCode      院校代码（教育部码）
  universityName      院校名称
  officialWebsite     学校官网
  enrollmentCharter   招生章程 / 专升本专栏（可能为 null）
  syllabus            考试大纲相关链接（可能为 null）

用法：
  cd backend && python scripts/fetch_enrollment_schools_markdown.py -o data/zsb_enrollment_schools.md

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
from typing import Any, Dict, List, Optional

BASE_URL = "https://zsb.hneao.cn/api/business/getEnrollmentSchools"


def fetch_schools(verify_ssl: bool, timeout: int = 60) -> Dict[str, Any]:
    req = urllib.request.Request(
        BASE_URL,
        headers={
            "Accept": "application/json",
            "User-Agent": "fetch_enrollment_schools_markdown/1.0 (+https://github.com)",
        },
        method="GET",
    )
    context = None if verify_ssl else ssl._create_unverified_context()
    with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def escape_md_table_cell(text: str) -> str:
    if not text:
        return ""
    s = str(text).replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\n", "<br>")
    s = s.replace("|", "｜")
    return s.strip()


def _link_or_dash(url: Optional[str]) -> str:
    if not url:
        return "—"
    u = str(url).strip()
    if not u:
        return "—"
    if len(u) > 48:
        short = u[:32] + "…"
        return f"[{short}]({u})"
    return f"[{u}]({u})"


def build_markdown(payload: Dict[str, Any], *, source_url: str = BASE_URL) -> str:
    code = payload.get("code")
    msg = payload.get("msg", "")
    if code not in (200, 0, None) and code is not None:
        raise RuntimeError(f"接口异常 code={code!r} msg={msg!r}")

    rows: List[Dict[str, Any]] = list(payload.get("data") or [])
    now = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")

    def sort_key(r: Dict[str, Any]):
        c = str(r.get("universityCode") or "")
        try:
            return (0, int(c))
        except ValueError:
            return (1, c)

    rows = sorted(rows, key=sort_key)

    lines: List[str] = [
        "---",
        'title: "湖南省专升本招生院校（省教育考试院）"',
        f"generated_at: {now}",
        f"source_api: {json.dumps(source_url, ensure_ascii=False)}",
        f"school_count: {len(rows)}",
        "lang: zh-CN",
        "---",
        "",
        "# 湖南省普通高校专升本招生院校",
        "",
        "> **说明**：本文档由官方接口自动生成，仅供复习与知识库检索；链接与政策以各院校官网及当年简章为准。",
        "",
        f"> **数据来源**：<{source_url}>  ",
        f"> **生成时间**：{now}  ",
        f"> **接口状态**：{escape_md_table_cell(str(msg)) if msg else '—'}（code={code}）  ",
        f"> **院校数量**：{len(rows)} 所",
        "",
        "## 院校总表",
        "",
        "| 院校代码 | 院校名称 | 学校官网 | 招生简章/专栏 | 考试大纲链接 |",
        "| ---: | --- | --- | --- | --- |",
    ]

    for r in rows:
        name = escape_md_table_cell(str(r.get("universityName", "")))
        ucode = escape_md_table_cell(str(r.get("universityCode", "")))
        ow = r.get("officialWebsite")
        ec = r.get("enrollmentCharter")
        sy = r.get("syllabus")
        cells = [
            ucode,
            name,
            _link_or_dash(ow),
            _link_or_dash(ec),
            _link_or_dash(sy),
        ]
        lines.append("| " + " | ".join(cells) + " |")

    lines.extend(["", "## 分院校说明", ""])

    for r in rows:
        name = str(r.get("universityName", "")).strip() or "（未命名）"
        ucode = str(r.get("universityCode", "")).strip()
        lines.append(f"### {ucode} {name}")
        lines.append("")

        def line_item(label: str, url: Optional[Any]):
            u = url if url is None else str(url).strip()
            if u:
                lines.append(f"- **{label}**：<{u}>")
            else:
                lines.append(f"- **{label}**：（接口未提供）")

        line_item("学校官网", r.get("officialWebsite"))
        line_item("招生简章/专升本专栏", r.get("enrollmentCharter"))
        line_item("考试大纲/相关通知", r.get("syllabus"))
        lines.append("")

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="拉取专升本招生院校并生成 Markdown")
    parser.add_argument(
        "-o",
        "--output",
        default="zsb_enrollment_schools.md",
        help="输出 .md 路径（默认当前目录 zsb_enrollment_schools.md）",
    )
    parser.add_argument(
        "--no-verify-ssl",
        action="store_true",
        help="跳过 HTTPS 证书校验",
    )
    args = parser.parse_args()
    verify_ssl = not args.no_verify_ssl

    try:
        payload = fetch_schools(verify_ssl=verify_ssl)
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

    n = len(payload.get("data") or [])
    print(f"已写入 {args.output}（共 {n} 所院校）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
