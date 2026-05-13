"""向量存储层共享类型。"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class KnowledgeChunk:
    """知识块模型：文档切分后的最小检索单元。"""

    chunk_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    document_id: str = ""
    content: str = ""
    vector: List[float] = field(default_factory=list)
    chunk_index: int = 0
    start_position: int = 0
    end_position: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)
    status: str = "active"
    created_at: str = field(
        default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    )

    def to_dict(self, include_vector: bool = False) -> Dict[str, Any]:
        result = {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "content": self.content,
            "chunk_index": self.chunk_index,
            "start_position": self.start_position,
            "end_position": self.end_position,
            "metadata": self.metadata,
            "status": self.status,
            "created_at": self.created_at,
        }
        if include_vector:
            result["vector"] = self.vector
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> KnowledgeChunk:
        return cls(
            chunk_id=data.get("chunk_id", str(uuid.uuid4())),
            document_id=data.get("document_id", ""),
            content=data.get("content", ""),
            vector=data.get("vector", []),
            chunk_index=data.get("chunk_index", 0),
            start_position=data.get("start_position", 0),
            end_position=data.get("end_position", 0),
            metadata=data.get("metadata", {}),
            status=data.get("status", "active"),
            created_at=data.get(
                "created_at",
                time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            ),
        )

    @property
    def document_title(self) -> str:
        return self.metadata.get("document_title", "")

    @property
    def source_type(self) -> str:
        return self.metadata.get("source_type", "official")
