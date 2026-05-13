"""
文档存储抽象接口
定义统一的文档存储操作，支持本地文件系统和云存储实现
"""

from abc import ABC, abstractmethod
from typing import BinaryIO, Optional, Dict, Any
from dataclasses import dataclass


@dataclass
class DocumentMetadata:
    """文档元数据"""
    document_id: str
    filename: str
    content_type: str
    size: int
    created_at: str
    updated_at: Optional[str] = None
    custom_meta: Optional[Dict[str, Any]] = None


class DocumentStore(ABC):
    """
    文档存储抽象接口
    支持文档的上传、下载、删除和元数据管理
    """

    @abstractmethod
    async def upload(
        self,
        file: BinaryIO,
        filename: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> DocumentMetadata:
        """
        上传文档

        Args:
            file: 文件二进制流
            filename: 原始文件名
            metadata: 自定义元数据，可包含 document_id 字段指定文档ID
                     若提供 document_id，则使用该ID；否则由存储生成新ID

        Returns:
            上传后的文档元数据（包含实际使用的 document_id）
        """
        pass

    @abstractmethod
    async def download(self, document_id: str) -> BinaryIO:
        """
        下载文档

        Args:
            document_id: 文档ID

        Returns:
            文件二进制流

        Raises:
            FileNotFoundError: 文档不存在
        """
        pass

    @abstractmethod
    async def delete(self, document_id: str) -> bool:
        """
        删除文档

        Args:
            document_id: 文档ID

        Returns:
            是否删除成功
        """
        pass

    @abstractmethod
    async def get_metadata(self, document_id: str) -> Optional[DocumentMetadata]:
        """
        获取文档元数据

        Args:
            document_id: 文档ID

        Returns:
            文档元数据，不存在则返回None
        """
        pass

    @abstractmethod
    async def list_documents(
        self,
        prefix: Optional[str] = None,
        limit: int = 100,
        offset: int = 0
    ) -> list:
        """
        列出文档列表

        Args:
            prefix: 前缀过滤
            limit: 数量限制
            offset: 偏移量

        Returns:
            文档元数据列表
        """
        pass

    @abstractmethod
    async def exists(self, document_id: str) -> bool:
        """
        检查文档是否存在

        Args:
            document_id: 文档ID

        Returns:
            是否存在
        """
        pass
