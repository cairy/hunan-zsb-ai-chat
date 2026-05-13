"""chat 分层依赖约束测试。"""

from __future__ import annotations

import ast
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[4]


def _collect_imports(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level and module:
                imports.add(f"{'.' * node.level}{module}")
            elif node.level and not module:
                imports.add("." * node.level)
            else:
                imports.add(module)
    return imports


def test_turn_facade_does_not_depend_on_low_level_rag_modules():
    # 新 facade 在 services/domain/chat/facade.py（已不含低层依赖）
    facade_file = BACKEND_DIR / "services/domain/chat/facade.py"
    imports = _collect_imports(facade_file)
    forbidden_prefixes = ("repositories.",)
    for item in imports:
        assert not item.startswith(forbidden_prefixes), f"facade 不应直接依赖仓库层: {item}"


def test_presentation_layer_stays_pure_without_repo_or_db_dependency():
    # chat.py 路由函数只依赖 execute_json_turn / execute_stream_turn 与 ChatRuntimeDeps（经 deps 注入），不直接依赖 repositories。
    api_chat_file = BACKEND_DIR / "api/routes/chat.py"
    imports = _collect_imports(api_chat_file)
    forbidden_prefixes = ("repositories.",)
    for item in imports:
        assert not item.startswith(forbidden_prefixes), (
            f"api/routes/chat.py 发现不允许的仓库层依赖: {item}"
        )
