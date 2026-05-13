"""文档处理层共享类型。"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class Document:
    """知识库文档模型：存储原始政策文档的元信息。"""

    document_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    title: str = ""
    filename: str = ""
    source_type: str = "official"
    source_url: Optional[str] = None
    file_type: str = "md"
    file_path: Optional[str] = None
    status: str = "pending"
    chunk_count: int = 0
    error_message: Optional[str] = None
    publish_date: Optional[str] = None
    effective_date: Optional[str] = None
    created_at: str = field(
        default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    )
    updated_at: str = field(
        default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    )
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "document_id": self.document_id,
            "title": self.title,
            "filename": self.filename,
            "source_type": self.source_type,
            "source_url": self.source_url,
            "file_type": self.file_type,
            "file_path": self.file_path,
            "status": self.status,
            "chunk_count": self.chunk_count,
            "error_message": self.error_message,
            "publish_date": self.publish_date,
            "effective_date": self.effective_date,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "extra": self.extra,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Document:
        return cls(
            document_id=data.get("document_id", str(uuid.uuid4())),
            title=data.get("title", ""),
            filename=data.get("filename", ""),
            source_type=data.get("source_type", "official"),
            source_url=data.get("source_url"),
            file_type=data.get("file_type", "md"),
            file_path=data.get("file_path"),
            status=data.get("status", "pending"),
            chunk_count=data.get("chunk_count", 0),
            error_message=data.get("error_message"),
            publish_date=data.get("publish_date"),
            effective_date=data.get("effective_date"),
            created_at=data.get(
                "created_at",
                time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            ),
            updated_at=data.get(
                "updated_at",
                time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            ),
            extra=data.get("extra", {}),
        )

    def update_status(self, status: str, error_message: Optional[str] = None) -> None:
        self.status = status
        self.error_message = error_message
        self.updated_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def set_chunk_count(self, count: int) -> None:
        self.chunk_count = count
        self.updated_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
