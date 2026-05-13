import os
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes.knowledge import get_document_management_service
from api.deps import get_knowledge_upload_dir
from api.exceptions import register_exception_handlers
from api.routes.knowledge import knowledge_admin_router, knowledge_public_router


class FakeDocumentManagementService:
    def __init__(self):
        self.docs = {
            "doc_existing": {
                "document_id": "doc_existing",
                "status": "completed",
                "chunk_count": 3,
                "error_message": None,
                "updated_at": "2026-04-20T10:00:00"
            }
        }

    def create_document_record(self, filename, file_path, file_type, source_type="official", metadata=None):
        doc_id = "doc_new"
        self.docs[doc_id] = {
            "document_id": doc_id,
            "status": "pending",
            "chunk_count": 0,
            "error_message": None,
            "updated_at": "2026-04-20T10:01:00"
        }
        return SimpleNamespace(document_id=doc_id, status="pending")

    async def process_document(self, document_id):
        if document_id in self.docs:
            self.docs[document_id]["status"] = "completed"
            self.docs[document_id]["chunk_count"] = 2

    def get_document_status(self, document_id):
        return self.docs.get(document_id)

    def list_documents(self, page=1, page_size=20, status=None):
        items = list(self.docs.values())
        if status:
            items = [i for i in items if i["status"] == status]
        return {
            "items": items[:page_size],
            "pagination": {"page": page, "page_size": page_size, "total": len(items)}
        }

    async def reindex_document(self, document_id):
        if document_id not in self.docs:
            return None
        self.docs[document_id]["status"] = "pending"
        return {"document_id": document_id, "status": "pending"}

    async def delete_document(self, document_id):
        return self.docs.pop(document_id, None) is not None

    async def reset_vector_store(self):
        for d in self.docs.values():
            d["status"] = "pending"
            d["chunk_count"] = 0
        return {"documents_marked_pending": len(self.docs)}


def _token_header():
    # 环境变量存在但为空时，get 的 default 不会生效，需显式 or
    token = os.environ.get("ADMIN_API_TOKEN") or "dev-admin-token"
    return {"Authorization": f"Bearer {token}"}


def _build_client(tmp_path, monkeypatch):
    fake_service = FakeDocumentManagementService()
    token = os.environ.get("ADMIN_API_TOKEN") or "dev-admin-token"
    monkeypatch.setenv("ADMIN_API_TOKEN", token)
    app = FastAPI()
    register_exception_handlers(app)
    app.state.document_management_service = fake_service
    app.dependency_overrides[get_document_management_service] = lambda: fake_service
    app.dependency_overrides[get_knowledge_upload_dir] = lambda: str(tmp_path)
    app.include_router(knowledge_public_router)
    app.include_router(knowledge_admin_router)
    return TestClient(app), fake_service


def test_upload_returns_pending_with_doc_id(tmp_path, monkeypatch):
    client, _ = _build_client(tmp_path, monkeypatch)

    response = client.post(
        "/knowledge/upload",
        headers=_token_header(),
        files={"file": ("policy.md", b"# Title\n\ntest content", "text/markdown")},
        data={
            "source_url": "https://example.com/policy",
            "source_type": "official",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["document_id"] == "doc_new"
    assert payload["index_status"] == "pending"


def test_status_query_success(tmp_path, monkeypatch):
    client, _ = _build_client(tmp_path, monkeypatch)

    response = client.get("/knowledge/index/doc_existing/status", headers=_token_header())
    assert response.status_code == 200
    payload = response.json()
    assert payload["data"]["status"] == "completed"


def test_reindex_and_delete_success(tmp_path, monkeypatch):
    client, _ = _build_client(tmp_path, monkeypatch)

    reindex_resp = client.post("/knowledge/index/doc_existing/reindex", headers=_token_header())
    assert reindex_resp.status_code == 200
    assert reindex_resp.json()["data"]["status"] == "pending"

    delete_resp = client.delete("/knowledge/documents/doc_existing", headers=_token_header())
    assert delete_resp.status_code == 200
    assert delete_resp.json()["status"] == "ok"


def test_unauthorized_request_rejected(tmp_path, monkeypatch):
    client, _ = _build_client(tmp_path, monkeypatch)
    response = client.get("/knowledge/documents")
    assert response.status_code == 401


def test_documents_pagination(tmp_path, monkeypatch):
    client, _ = _build_client(tmp_path, monkeypatch)
    response = client.get("/knowledge/documents?page=1&page_size=10", headers=_token_header())
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert "items" in payload["data"]
    assert payload["data"]["pagination"]["total"] >= 1


def test_vector_store_reset_requires_reset_word(tmp_path, monkeypatch):
    client, _ = _build_client(tmp_path, monkeypatch)
    r = client.post(
        "/knowledge/vector-store/reset",
        headers=_token_header(),
        data={"confirm": "no"},
    )
    assert r.status_code == 400


def test_vector_store_reset_ok(tmp_path, monkeypatch):
    client, _ = _build_client(tmp_path, monkeypatch)
    r = client.post(
        "/knowledge/vector-store/reset",
        headers=_token_header(),
        data={"confirm": "RESET"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["data"]["documents_marked_pending"] >= 1
