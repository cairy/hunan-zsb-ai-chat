#!/usr/bin/env python3
"""
将省考试院公开接口数据写入当前 `DATABASE_URL` 对应关系库中的 `zsb_*` 表（与 `fetch_*.md` 并行，不自动建向量索引）。

确保已配置 `backend/.env` 或环境变量，使本进程能加载 ``config`` 子模块（如 ``config.knowledge``）与 ``get_db_session``。

用法（在 backend 目录）:
  python scripts/ingest_zsb_data.py --all
  python scripts/ingest_zsb_data.py --examination --no-verify-ssl
"""

from __future__ import annotations

import argparse
import os
import sys

# 与 fetch 脚本一致：以 backend 为工作目录
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from services.domain.zsb.ingest import (  # noqa: E402
    sync_enrollment,
    sync_examination,
    sync_schedule,
    sync_zydk,
)


def main() -> int:
    p = argparse.ArgumentParser(
        description="省专升本结构化数据同步（使用 DATABASE_URL）"
    )
    p.add_argument("--all", action="store_true", help="四路全量")
    p.add_argument("--enrollment", action="store_true")
    p.add_argument("--examination", action="store_true")
    p.add_argument("--schedule", action="store_true")
    p.add_argument("--zydk", action="store_true")
    p.add_argument(
        "--no-verify-ssl",
        action="store_true",
        help="跳过 HTTPS 证书校验",
    )
    args = p.parse_args()
    verify = not args.no_verify_ssl
    if not (
        args.all
        or any((args.enrollment, args.examination, args.schedule, args.zydk))
    ):
        args.all = True
    try:
        if args.all or args.enrollment:
            n = sync_enrollment(verify_ssl=verify)
            print(f"[enrollment] {n} 所院校")
        if args.all or args.examination:
            n = sync_examination(verify_ssl=verify)
            print(f"[examination] {n} 条专业")
        if args.all or args.schedule:
            n = sync_schedule(verify_ssl=verify)
            print(f"[schedule] {n} 项")
        if args.all or args.zydk:
            n = sync_zydk(verify_ssl=verify)
            print(f"[zydk] {n} 行")
    except Exception as e:
        print(f"失败: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
