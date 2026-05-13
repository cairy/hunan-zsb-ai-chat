#!/usr/bin/env python3
"""
从湖南省教育考试院专升本「关键日程安排」接口拉取数据，生成 Markdown 知识文档。

数据来源：https://zsb.hneao.cn/api/commonProblem/getKeySchedule
字段含义（接口返回）：
  stageCode         阶段编码（如 bm 报名、jf 志愿填报）
  stageName         阶段名称
  zyzj              接口内部标记（多为 \"0\"）
  stageStartTime    阶段开始时间（服务器时区字符串）
  stageEndTime      阶段结束时间
  timeExpression    官网展示用时间文案（可能含多段说明）

用法：
  cd backend && python scripts/fetch_key_schedule_markdown.py -o data/zsb_key_schedule.md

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
from typing import Any, Dict, List

BASE_URL = "https://zsb.hneao.cn/api/commonProblem/getKeySchedule"


def fetch_schedule(verify_ssl: bool, timeout: int = 60) -> Dict[str, Any]:
    req = urllib.request.Request(
        BASE_URL,
        headers={
            "Accept": "application/json",
            "User-Agent": "fetch_key_schedule_markdown/1.0 (+https://github.com)",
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


def build_markdown(payload: Dict[str, Any], *, source_url: str = BASE_URL) -> str:
    code = payload.get("code")
    msg = payload.get("msg", "")
    if code not in (200, 0, None) and code is not None:
        raise RuntimeError(f"接口异常 code={code!r} msg={msg!r}")

    rows: List[Dict[str, Any]] = list(payload.get("data") or [])
    now = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")

    # 按开始时间排序，便于阅读
    def sort_key(r: Dict[str, Any]):
        t = str(r.get("stageStartTime") or "")
        return t

    rows = sorted(rows, key=sort_key)

    lines: List[str] = [
        "---",
        'title: "湖南省专升本关键日程安排（省教育考试院）"',
        f"generated_at: {now}",
        f"source_api: {json.dumps(source_url, ensure_ascii=False)}",
        f"stage_count: {len(rows)}",
        "lang: zh-CN",
        "---",
        "",
        "# 湖南省普通高校专升本关键日程安排",
        "",
        "> **说明**：本文档由官方接口自动生成，仅供复习与知识库检索；具体以湖南省教育考试院、报名系统当年公告为准。",
        "",
        f"> **数据来源**：<{source_url}>  ",
        f"> **生成时间**：{now}  ",
        f"> **接口状态**：{escape_md_table_cell(str(msg)) if msg else '—'}（code={code}）  ",
        "",
        "## 日程总表",
        "",
        "| 阶段名称 | 官网展示文案 |",
        "| --- | --- |",
    ]

    for r in rows:
        cells = [
            escape_md_table_cell(r.get("stageName", "")),
            escape_md_table_cell(r.get("timeExpression", "")),
        ]
        lines.append("| " + " | ".join(cells) + " |")

    lines.extend(["", "## 分项说明", ""])

    for i, r in enumerate(rows, start=1):
        name = str(r.get("stageName", "")).strip() or "（未命名阶段）"
        lines.append(f"### {i}. {name}")
        lines.append("")
        te = str(r.get("timeExpression") or "").strip()
        if te:
            lines.append(f"- **官网展示文案**：{te}")
        lines.append("")

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="拉取专升本关键日程并生成 Markdown")
    parser.add_argument(
        "-o",
        "--output",
        default="zsb_key_schedule.md",
        help="输出 .md 路径（默认当前目录 zsb_key_schedule.md）",
    )
    parser.add_argument(
        "--no-verify-ssl",
        action="store_true",
        help="跳过 HTTPS 证书校验（本机证书链异常时使用）",
    )
    args = parser.parse_args()
    verify_ssl = not args.no_verify_ssl

    try:
        payload = fetch_schedule(verify_ssl=verify_ssl)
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
    print(f"已写入 {args.output}（共 {n} 个阶段）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
