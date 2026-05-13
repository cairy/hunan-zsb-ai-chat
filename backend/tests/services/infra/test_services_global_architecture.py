"""services 全局分层约束测试。"""

from __future__ import annotations

from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[3]

# 业务层禁止直访的向量库私有/底层入口；统一通过 services.infra.vector.base 接口。
_FORBIDDEN_VECTOR_ACCESS_PATTERNS = (
    "._collection",  # ChromaDB 私有 collection 句柄
    ".vector._",  # 形如 self.vector._foo 的私有成员越权
    ".vector.search(",  # 旁路 VectorStore.search 接口直接调底层 SDK
)

# 这些目录是 vector 的"内部"，按定义可以访问私有；其他目录都属于业务层。
_VECTOR_INFRA_PREFIX = (BACKEND_DIR / "services/infra/vector").resolve()


def _iter_business_py_files():
    """遍历 backend/ 下的业务 Python 源（排除 vector infra、tests、scripts）。"""
    skip_prefixes = (
        _VECTOR_INFRA_PREFIX,
        (BACKEND_DIR / "tests").resolve(),
        (BACKEND_DIR / "scripts").resolve(),
        (BACKEND_DIR / ".venv").resolve(),
        (BACKEND_DIR / "vendor").resolve(),
    )
    for path in BACKEND_DIR.rglob("*.py"):
        rp = path.resolve()
        if any(str(rp).startswith(str(skip)) for skip in skip_prefixes):
            continue
        yield rp


def test_business_layer_does_not_access_vector_private_internals():
    """守门：业务层不得直接触碰向量库底层（防止跨层污染再次出现）。"""
    offenses: list[str] = []
    for path in _iter_business_py_files():
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for pattern in _FORBIDDEN_VECTOR_ACCESS_PATTERNS:
            if pattern in content:
                offenses.append(f"{path.relative_to(BACKEND_DIR)}: 包含禁用模式 {pattern!r}")
    assert not offenses, "业务层禁止直访向量库内部，违规：\n" + "\n".join(offenses)


def test_retrieval_service_does_not_access_vector_private_collection():
    content = (BACKEND_DIR / "services/core/rag/retrieval.py").read_text(encoding="utf-8")
    assert "._collection" not in content


def test_zsb_messaging_init_does_not_use_import_star():
    content = (
        BACKEND_DIR / "services/domain/zsb/messaging/__init__.py"
    ).read_text(encoding="utf-8")
    assert "import *" not in content


def test_knowledge_service_does_not_expose_raw_retrieval_handle():
    content = (BACKEND_DIR / "services/knowledge/service.py").read_text(encoding="utf-8")
    assert "self.retrieval =" not in content
