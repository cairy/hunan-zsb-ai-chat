#!/usr/bin/env bash
# SCF Web 函数一键打包：清空 ./vendor → 安装精简依赖 → 打包到 ../deployment.zip。
# 行为与 backend/docs/tencent-cloud-deployment.md「1. 准备代码包」保持一致。
#
# 用法：
#   bash backend/pack.sh        # 项目根目录调用
#   ./backend/pack.sh           # 同上（需 chmod +x）
#
# 注意：本脚本使用 `python3 -m pip`，请先激活与 requirements-scf.txt 兼容的 venv。

set -euo pipefail

cd "$(dirname "$0")"

echo "==> 清空并重建 ./vendor"
rm -rf vendor
python3 -m pip install -r requirements-scf.txt -t ./vendor

ZIP_PATH="../deployment.zip"
echo "==> 移除旧的 ${ZIP_PATH}（若存在）"
rm -f "$ZIP_PATH"

echo "==> 打包 -> ${ZIP_PATH}"
if command -v zip >/dev/null 2>&1; then
    zip -rq "$ZIP_PATH" . \
        -x ".env" \
        -x "data/*" \
        -x "*/__pycache__/*" \
        -x "*.pyc" \
        -x ".pytest_cache/*" \
        -x ".mypy_cache/*" \
        -x ".ruff_cache/*" \
        -x "*.zip"
else
    echo "    未找到 zip 命令，回退到 python3 zipfile（如需提速可 sudo apt-get install -y zip）"
    python3 - "$ZIP_PATH" <<'PY'
import fnmatch
import os
import sys
import zipfile

zip_path = sys.argv[1]
EXCLUDES = [
    ".env",
    "data/*",
    "*/__pycache__/*",
    "*.pyc",
    ".pytest_cache/*",
    ".mypy_cache/*",
    ".ruff_cache/*",
    "*.zip",
]

def excluded(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in EXCLUDES)

with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk("."):
        # 任何层级剪掉 __pycache__；顶层再剪 data/、各类缓存目录
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        if root == ".":
            dirs[:] = [
                d for d in dirs
                if d not in ("data", ".pytest_cache", ".mypy_cache", ".ruff_cache")
            ]
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, ".")
            if excluded(rel):
                continue
            zf.write(full, rel)
PY
fi

ABS_PATH="$(cd "$(dirname "$ZIP_PATH")" && pwd)/$(basename "$ZIP_PATH")"
SIZE="$(du -h "$ZIP_PATH" | awk '{print $1}')"
echo "==> 完成：${ABS_PATH}  (${SIZE})"
