#!/usr/bin/env python3
"""Audit config usage in backend Python files and generate markdown inventory."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List


@dataclass
class UsageRecord:
    """Represents a single matched usage location."""

    path: str
    line: int
    kind: str
    detail: str


def _is_os_environ_get_call(node: ast.Call) -> bool:
    """Return True when call is exactly os.environ.get(...)."""
    func = node.func
    if not isinstance(func, ast.Attribute) or func.attr != "get":
        return False

    value = func.value
    if not isinstance(value, ast.Attribute) or value.attr != "environ":
        return False

    base = value.value
    return isinstance(base, ast.Name) and base.id == "os"


def _scan_python_file(file_path: Path, backend_root: Path) -> List[UsageRecord]:
    """Scan one Python file and return matched usage records."""
    records: List[UsageRecord] = []

    try:
        source = file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        source = file_path.read_text(encoding="utf-8", errors="replace")

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        rel = file_path.relative_to(backend_root).as_posix()
        records.append(
            UsageRecord(
                path=rel,
                line=exc.lineno or 1,
                kind="parse_error",
                detail=f"SyntaxError: {exc.msg}",
            )
        )
        return records

    rel_path = file_path.relative_to(backend_root).as_posix()

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "config":
            names = ", ".join(alias.name for alias in node.names)
            records.append(
                UsageRecord(
                    path=rel_path,
                    line=node.lineno,
                    kind="from_config_import",
                    detail=f"from config import {names}",
                )
            )
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "config":
                    detail = "import config"
                    if alias.asname:
                        detail += f" as {alias.asname}"
                    records.append(
                        UsageRecord(
                            path=rel_path,
                            line=node.lineno,
                            kind="import_config",
                            detail=detail,
                        )
                    )
        elif isinstance(node, ast.Call) and _is_os_environ_get_call(node):
            records.append(
                UsageRecord(
                    path=rel_path,
                    line=node.lineno,
                    kind="os_environ_get",
                    detail="os.environ.get(...)",
                )
            )

    return records


def _format_markdown(
    records: List[UsageRecord],
    total_files: int,
    backend_root: Path,
) -> str:
    """Build markdown report content from scan records."""
    report_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    from_config_import = [r for r in records if r.kind == "from_config_import"]
    import_config = [r for r in records if r.kind == "import_config"]
    os_environ_get = [r for r in records if r.kind == "os_environ_get"]
    parse_errors = [r for r in records if r.kind == "parse_error"]

    lines: List[str] = []
    lines.append("# Config Usage Inventory")
    lines.append("")
    lines.append(f"- 生成时间: {report_time}")
    lines.append(f"- 扫描目录: `{backend_root.as_posix()}`")
    lines.append(f"- 扫描 Python 文件数: **{total_files}**")
    lines.append("")
    lines.append("## 统计摘要")
    lines.append("")
    lines.append("| 类型 | 数量 |")
    lines.append("|---|---:|")
    lines.append(f"| `from config import ...` | {len(from_config_import)} |")
    lines.append(f"| `import config` | {len(import_config)} |")
    lines.append(f"| `os.environ.get(...)` | {len(os_environ_get)} |")
    lines.append(f"| 语法解析错误 | {len(parse_errors)} |")
    lines.append("")

    def append_section(title: str, section_records: List[UsageRecord]) -> None:
        lines.append(f"## {title}")
        lines.append("")
        if not section_records:
            lines.append("- 无")
            lines.append("")
            return

        lines.append("| 文件 | 行号 | 代码模式 |")
        lines.append("|---|---:|---|")
        for record in sorted(section_records, key=lambda x: (x.path, x.line)):
            lines.append(f"| `{record.path}` | {record.line} | `{record.detail}` |")
        lines.append("")

    append_section("from config import 位置", from_config_import)
    append_section("import config 位置", import_config)
    append_section("os.environ.get 使用位置", os_environ_get)

    if parse_errors:
        lines.append("## 解析错误")
        lines.append("")
        lines.append("| 文件 | 行号 | 错误 |")
        lines.append("|---|---:|---|")
        for record in sorted(parse_errors, key=lambda x: (x.path, x.line)):
            lines.append(f"| `{record.path}` | {record.line} | `{record.detail}` |")
        lines.append("")

    return "\n".join(lines)


def main() -> None:
    """Entry point for config usage inventory generation."""
    script_path = Path(__file__).resolve()
    backend_root = script_path.parent.parent
    docs_dir = backend_root / "docs"
    output_path = docs_dir / "config-usage-inventory.md"

    py_files = sorted(
        path
        for path in backend_root.rglob("*.py")
        if path.is_file() and ".venv" not in path.parts and "__pycache__" not in path.parts
    )

    all_records: List[UsageRecord] = []
    for py_file in py_files:
        all_records.extend(_scan_python_file(py_file, backend_root))

    docs_dir.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        _format_markdown(all_records, len(py_files), backend_root),
        encoding="utf-8",
    )

    from_config_import_count = sum(1 for r in all_records if r.kind == "from_config_import")
    import_config_count = sum(1 for r in all_records if r.kind == "import_config")
    os_environ_get_count = sum(1 for r in all_records if r.kind == "os_environ_get")
    parse_error_count = sum(1 for r in all_records if r.kind == "parse_error")

    print("Config usage audit completed.")
    print(f"Scanned Python files: {len(py_files)}")
    print(f"from config import count: {from_config_import_count}")
    print(f"import config count: {import_config_count}")
    print(f"os.environ.get count: {os_environ_get_count}")
    print(f"parse error count: {parse_error_count}")
    print(f"Report written to: {output_path.as_posix()}")


if __name__ == "__main__":
    main()
