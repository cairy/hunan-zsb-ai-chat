#!/usr/bin/env python3
"""
将附件4 CSV（免试竞赛赛项对应专科专业类汇总表）导入本地 `zsb_competition_exemption_rows` 表。

用法（在 backend 目录）:
  python scripts/import_competition_exemption.py ../docs/附件4.2026年普通高校专升本考试免试竞赛赛项对应专科专业类汇总表.csv
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

# 以 backend 为工作目录
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from services.infra.database import create_tables, get_db_session  # noqa: E402
from repositories.zsb_data_repo import (  # noqa: E402
    ZSB_DATASET_COMPETITION_EXEMPTION,
    ZsbDataRepository,
)


def _read_csv(path: str) -> list[dict]:
    """读取 CSV，返回去重后的行字典列表。"""
    rows: list[dict] = []
    seen: set[str] = set()
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            num = (r.get("赛项编号") or "").strip()
            cat = (r.get("类别") or "").strip()
            name = (r.get("赛道/赛项") or "").strip()
            code = (r.get("专业类代码") or "").strip()
            major = (r.get("对应专业类") or "").strip()
            if not num or not name or not major:
                continue
            key = f"{num}|{cat}|{name}|{code}|{major}"
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "competition_number": int(num) if num.isdigit() else 0,
                    "competition_category": cat,
                    "competition_name": name,
                    "major_category_code": code,
                    "major_category_name": major,
                }
            )
    return rows


def main() -> int:
    p = argparse.ArgumentParser(description="导入免试竞赛赛项对应关系到结构化表")
    p.add_argument("csv_path", help="附件4 CSV 文件路径")
    args = p.parse_args()

    csv_path = Path(args.csv_path)
    if not csv_path.is_file():
        print(f"文件不存在: {csv_path}", file=sys.stderr)
        return 1

    raw_rows = _read_csv(str(csv_path))
    if not raw_rows:
        print("CSV 中无有效数据", file=sys.stderr)
        return 1

    create_tables()
    with get_db_session() as session:
        repo = ZsbDataRepository(session)
        ds = repo.get_or_create_dataset(
            ZSB_DATASET_COMPETITION_EXEMPTION,
            title="免试竞赛赛项对应关系",
            user_self_service_url="https://zsb.hneao.cn/ks/",
            user_howto_steps="按赛项名称或专科专业类查询可参加的技能竞赛免试项目。",
            short_hint="输入赛项名或专业类名查询对应关系",
        )
        run = repo.replace_competition_exemption(
            ds.id,
            raw_rows,
            note=f"CSV导入: {csv_path.name}",
        )
        session.commit()
        print(
            f"已导入 {run.row_count} 条记录到数据集 '{ZSB_DATASET_COMPETITION_EXEMPTION}' "
            f"(ingest_run_id={run.id})"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
