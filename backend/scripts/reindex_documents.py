"""
重建现有知识库文档索引。

用法:
  python backend/scripts/reindex_documents.py
  python backend/scripts/reindex_documents.py --dry-run
  python backend/scripts/reindex_documents.py --limit 100 --offset 0
  python backend/scripts/reindex_documents.py --document-id doc_xxx
"""

import argparse
import asyncio
import os
import sys
from typing import List

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(CURRENT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from config.typed_settings import get_settings
from services.infra.database import get_db_session
from repositories.document_repo import DocumentRepository
from services.knowledge.documents_admin import DocumentManagementService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="重建知识库文档索引")
    parser.add_argument("--document-id", help="仅重建指定文档 ID")
    parser.add_argument("--limit", type=int, default=1000, help="批量读取文档上限（默认 1000）")
    parser.add_argument("--offset", type=int, default=0, help="批量读取偏移量（默认 0）")
    parser.add_argument("--dry-run", action="store_true", help="只打印待重建列表，不执行删除与重建")
    return parser.parse_args()


async def _preflight(service: DocumentManagementService) -> None:
    print("=== 运行前检查 ===")
    s = get_settings()
    print(
        "Provider 配置:",
        f"storage={s.storage_provider}",
        f"vector={s.vector_provider}",
        f"embedding={s.embedding_provider}",
    )
    stats = await service.knowledge_service.get_stats()
    print(
        "向量库状态:",
        f"health={stats.get('health_status', 'unknown')}",
        f"vector_count={stats.get('vector_count')}",
    )
    print("================")


def _load_document_ids(limit: int, offset: int, single_document_id: str = "") -> List[str]:
    with get_db_session() as db_session:
        repo = DocumentRepository(db_session)
        if single_document_id:
            doc = repo.get_by_id(single_document_id)
            return [doc.document_id] if doc else []
        docs = repo.list_all(limit=limit, offset=offset)
        return [doc.document_id for doc in docs]


async def run_reindex(args: argparse.Namespace) -> int:
    service = DocumentManagementService()
    await _preflight(service)
    document_ids = _load_document_ids(
        limit=max(args.limit, 1),
        offset=max(args.offset, 0),
        single_document_id=(args.document_id or "").strip(),
    )

    if not document_ids:
        print("未找到可重建索引的文档。")
        return 0

    print(f"准备重建索引，共 {len(document_ids)} 个文档")
    if args.dry_run:
        for document_id in document_ids:
            print(f"[dry-run] {document_id}")
        return 0

    ok_count = 0
    failed_ids: List[str] = []
    for document_id in document_ids:
        print(f"开始重建: {document_id}")
        try:
            await service.knowledge_service.delete_document(document_id)
            await service.process_document(document_id)
            status = service.get_document_status(document_id) or {}
            current_status = status.get("status", "unknown")
            chunk_count = status.get("chunk_count", 0)
            print(f"完成: {document_id} -> {current_status}, chunk_count={chunk_count}")
            if current_status == "completed":
                ok_count += 1
            else:
                failed_ids.append(document_id)
        except Exception as exc:
            failed_ids.append(document_id)
            print(f"失败: {document_id} -> {exc}")

    print(f"重建结束: success={ok_count}, failed={len(failed_ids)}")
    if failed_ids:
        print("失败文档:")
        for document_id in failed_ids:
            print(f"- {document_id}")
        return 1

    return 0


if __name__ == "__main__":
    cli_args = parse_args()
    raise SystemExit(asyncio.run(run_reindex(cli_args)))
