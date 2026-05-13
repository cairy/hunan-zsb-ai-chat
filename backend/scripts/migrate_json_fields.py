#!/usr/bin/env python3
"""
临时迁移脚本：把旧的手动 JSON 字符串列迁移到 SQLAlchemy JSON 原生列。

受影响的表与字段：
  sessions.metadata_json          -> metadata
  documents.metadata_json         -> metadata
  knowledge_chunks.metadata_json  -> metadata
  messages.sources_json           -> sources
  zsb_examination_major_rows.subjects_json -> subjects

用法（在项目根目录执行）：
  .venv/bin/python backend/scripts/migrate_json_fields.py

加 --dry-run 只打印计划不写入：
  .venv/bin/python backend/scripts/migrate_json_fields.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from typing import Any, Dict, List

# 默认数据库路径（与 .env.example 中默认值一致）
DEFAULT_DB = os.path.join(os.path.dirname(__file__), "..", "..", "data", "app.db")

MIGRATIONS = [
    # (table, old_column, new_column, default_value, needs_normalize)
    ("sessions", "metadata_json", "metadata", {}, False),
    ("documents", "metadata_json", "metadata", {}, False),
    ("knowledge_chunks", "metadata_json", "metadata", {}, False),
    ("messages", "sources_json", "sources", [], True),
    ("zsb_examination_major_rows", "subjects_json", "subjects", [], False),
]


def _resolve_db_path() -> str:
    """优先从 DATABASE_URL 解析路径，否则用默认位置。"""
    url = os.getenv("DATABASE_URL", "")
    if url.startswith("sqlite:///"):
        # sqlite:///./data/app.db  -> ./data/app.db
        path = url[len("sqlite:///"):]
        return os.path.abspath(path)
    return os.path.abspath(DEFAULT_DB)


def _get_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    cur = conn.execute(f"PRAGMA table_info({table})")
    return {row[1] for row in cur.fetchall()}


def _normalize_sources(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """兼容旧 messages.sources_json：把 score 迁移为 relevance_score。"""
    out: List[Dict[str, Any]] = []
    for raw in items or []:
        if not isinstance(raw, dict):
            continue
        d = dict(raw)
        if "relevance_score" not in d and "score" in d:
            try:
                d["relevance_score"] = float(d["score"])
            except (TypeError, ValueError):
                d["relevance_score"] = 0.0
        d.pop("score", None)
        out.append(d)
    return out


def _migrate_table(
    conn: sqlite3.Connection,
    table: str,
    old_col: str,
    new_col: str,
    default: Any,
    needs_normalize: bool,
    dry_run: bool,
) -> None:
    cols = _get_columns(conn, table)

    if old_col not in cols:
        print(f"  [跳过] {table}.{old_col} 已不存在")
        return

    if new_col in cols:
        print(f"  [警告] {table}.{new_col} 已存在，仅尝试迁移残留旧数据并删除旧列")
    else:
        print(f"  [添加列] {table}.{new_col}")
        if not dry_run:
            # SQLite 没有原生 JSON 类型，SQLAlchemy 映射为 TEXT
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {new_col} TEXT")

    # 迁移数据
    cur = conn.execute(
        f"SELECT id, {old_col} FROM {table} WHERE {old_col} IS NOT NULL"
    )
    rows = cur.fetchall()
    migrated = 0
    for row_id, raw in rows:
        try:
            parsed = json.loads(raw) if raw else default
        except json.JSONDecodeError:
            print(f"    [解析失败] {table} id={row_id}，使用默认值")
            parsed = default

        if needs_normalize and isinstance(parsed, list):
            parsed = _normalize_sources(parsed)

        if not dry_run:
            conn.execute(
                f"UPDATE {table} SET {new_col} = ? WHERE id = ?",
                (json.dumps(parsed, ensure_ascii=False) if parsed is not None else None, row_id),
            )
        migrated += 1

    if migrated:
        print(f"  [迁移数据] {table} 共 {migrated} 行")
    else:
        print(f"  [无数据] {table} 无需迁移")

    # 删除旧列（SQLite 3.35.0+ 支持 DROP COLUMN）
    print(f"  [删除列] {table}.{old_col}")
    if not dry_run:
        try:
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {old_col}")
        except sqlite3.OperationalError as e:
            print(f"    [警告] 删除旧列失败（可忽略）: {e}")


def main() -> int:
    parser = argparse.ArgumentParser(description="迁移 JSON 字段")
    parser.add_argument("--db", default=_resolve_db_path(), help="SQLite 数据库路径")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不实际写入")
    args = parser.parse_args()

    db_path = os.path.abspath(args.db)
    print(f"数据库: {db_path}")
    if not os.path.exists(db_path):
        print("错误：数据库文件不存在")
        return 1

    conn = sqlite3.connect(db_path)
    try:
        if args.dry_run:
            print("【Dry-run 模式，不会写入任何变更】")
        else:
            print("【开始迁移】")

        for table, old_col, new_col, default, needs_norm in MIGRATIONS:
            print(f"\n>>> 处理 {table}")
            if table not in {t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
                print(f"  [跳过] 表 {table} 不存在")
                continue
            _migrate_table(conn, table, old_col, new_col, default, needs_norm, args.dry_run)

        if not args.dry_run:
            conn.commit()
            print("\n【迁移完成，已提交】")
        else:
            print("\n【Dry-run 结束，未写入】")
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
