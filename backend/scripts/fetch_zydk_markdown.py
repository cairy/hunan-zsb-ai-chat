#!/usr/bin/env python3
"""
从湖南省教育考试院专升本「专本专业对应关系」接口拉取数据，生成本项目可用的 Markdown 知识文档。

数据来源：https://zsb.hneao.cn/api/zydk/list
字段含义（接口返回）：
  zkzy  专科专业（代码 + 名称）
  zkdl  专科大类
  bkdl  本科大类
  bkzy  本科专业（代码 + 名称）
  yxs   对应本科招生院校数量
  yxmd  本科招生院校名单（多所以英文逗号分隔）

用法：
  cd backend && python scripts/fetch_zydk_markdown.py -o data/zydk_zhuanye_guide.md

若本机 Python 校验 HTTPS 证书失败，可加：  --no-verify-ssl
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

BASE_URL = "https://zsb.hneao.cn/api/zydk/list"
DEFAULT_PAGE_SIZE = 500


def _fetch_page(
    page_num: int,
    page_size: int,
    verify_ssl: bool,
    timeout: int = 120,
) -> Dict[str, Any]:
    url = f"{BASE_URL}?pageNum={page_num}&pageSize={page_size}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "fetch_zydk_markdown/1.0 (+https://github.com)",
        },
        method="GET",
    )
    context = None if verify_ssl else ssl._create_unverified_context()
    with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def fetch_all_rows(
    page_size: int = DEFAULT_PAGE_SIZE,
    verify_ssl: bool = True,
) -> Tuple[int, List[Dict[str, Any]]]:
    """分页拉取全部 rows，返回 (total, rows)。"""
    first = _fetch_page(1, page_size, verify_ssl)
    code = first.get("code")
    if code not in (0, None, 200) and code is not None:
        raise RuntimeError(f"接口返回异常 code={code!r} msg={first.get('msg')!r}")
    total = int(first.get("total", 0))
    rows: List[Dict[str, Any]] = list(first.get("rows") or [])
    if total <= len(rows):
        return total, rows

    page = 2
    while len(rows) < total:
        chunk = _fetch_page(page, page_size, verify_ssl)
        part = chunk.get("rows") or []
        if not part:
            break
        rows.extend(part)
        page += 1
        if len(part) < page_size:
            break

    return total, rows


def escape_md_table_cell(text: str) -> str:
    """避免破坏 GFM 表格：管道符与换行。"""
    if not text:
        return ""
    s = text.replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\n", "<br>")
    s = s.replace("|", "｜")
    return s.strip()


def group_by_zkzy(rows: List[Dict[str, Any]]) -> Dict[str, Tuple[str, List[Dict[str, str]]]]:
    """
    key = 专科专业 zkzy 字符串
    value = (专科大类 zkdl, 该专科下所有对应本科行，字段已规范为 str)
    """
    buckets: Dict[str, Tuple[str, List[Dict[str, str]]]] = {}
    for r in rows:
        zkzy = str(r.get("zkzy", "")).strip()
        zkdl = str(r.get("zkdl", "")).strip()
        if not zkzy:
            continue
        line = {
            "bkdl": str(r.get("bkdl", "")).strip(),
            "bkzy": str(r.get("bkzy", "")).strip(),
            "yxs": str(r.get("yxs", "")).strip(),
            "yxmd": str(r.get("yxmd", "")).strip(),
        }
        if zkzy not in buckets:
            buckets[zkzy] = (zkdl, [line])
        else:
            buckets[zkzy][1].append(line)
    return buckets


def build_markdown(
    total: int,
    rows: List[Dict[str, Any]],
    *,
    source_url: str = BASE_URL,
) -> str:
    now = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    buckets = group_by_zkzy(rows)

    lines: List[str] = [
        "---",
        'title: "湖南省专升本专本专业对应关系（省教育考试院）"',
        f"generated_at: {now}",
        f"source_api: {json.dumps(source_url, ensure_ascii=False)}",
        f"record_total: {total}",
        "lang: zh-CN",
        "---",
        "",
        "# 湖南省普通高校专升本专本专业对应关系",
        "",
        "> **说明**：本文档由接口数据自动生成，仅供复习与知识库检索使用；报考以当年官方简章与系统为准。",
        "",
        f"> **数据来源**：<{source_url}>  ",
        f"> **生成时间**：{now}  ",
        f"> **记录条数**：{total}（按专科专业聚合为 {len(buckets)} 个专科专业小节）",
        "",
        "## 专科专业目录",
        "",
    ]

    for i, zkzy in enumerate(
        sorted(buckets.keys(), key=lambda x: (x.split()[0] if x else "", x)), start=1
    ):
        lines.append(f"{i}. {zkzy}")

    lines.extend(["", "---", ""])

    for zkzy in sorted(buckets.keys(), key=lambda x: (x.split()[0] if x else "", x)):
        zkdl, items = buckets[zkzy]
        lines.append(f"## {zkzy}")
        lines.append("")
        lines.append(f"**专科大类**：{escape_md_table_cell(zkdl) or '—'}")
        lines.append("")
        lines.append("| 本科大类 | 本科专业 | 对应招生院校数 | 本科招生院校 |")
        lines.append("| --- | --- | ---: | --- |")
        for it in sorted(items, key=lambda x: (x["bkdl"], x["bkzy"])):
            cells = [
                escape_md_table_cell(it["bkdl"]),
                escape_md_table_cell(it["bkzy"]),
                escape_md_table_cell(it["yxs"]),
                escape_md_table_cell(it["yxmd"]),
            ]
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="拉取 zydk/list 并生成 Markdown")
    parser.add_argument(
        "-o",
        "--output",
        default="zydk_zhuanye_guide.md",
        help="输出 .md 文件路径（默认当前目录 zydk_zhuanye_guide.md）",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=DEFAULT_PAGE_SIZE,
        help=f"分页大小（默认 {DEFAULT_PAGE_SIZE}，接口实测单次最多约 500 条）",
    )
    parser.add_argument(
        "--no-verify-ssl",
        action="store_true",
        help="跳过 HTTPS 证书校验（本机证书链异常时使用，有中间人风险）",
    )
    args = parser.parse_args()
    verify_ssl = not args.no_verify_ssl

    try:
        total, rows = fetch_all_rows(page_size=min(args.page_size, 500), verify_ssl=verify_ssl)
    except urllib.error.URLError as e:
        print(f"请求失败: {e}", file=sys.stderr)
        if verify_ssl and "CERTIFICATE_VERIFY_FAILED" in str(e):
            print("提示：可重试时附加 --no-verify-ssl", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"拉取或解析失败: {e}", file=sys.stderr)
        return 1

    md = build_markdown(total, rows)
    out_path = args.output
    try:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(md)
    except OSError as e:
        print(f"写入失败 {out_path}: {e}", file=sys.stderr)
        return 1

    print(f"已写入 {out_path}（共 {total} 条明细，{len(group_by_zkzy(rows))} 个专科专业小节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
