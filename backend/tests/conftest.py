"""pytest 从仓库根目录运行时也能解析 ``import main``（main 在 backend 根目录）。"""
import sys
from pathlib import Path

_backend_root = Path(__file__).resolve().parent.parent
_root = str(_backend_root)
if _root not in sys.path:
    sys.path.insert(0, _root)
