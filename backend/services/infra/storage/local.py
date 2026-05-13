"""
本地文件系统文档存储实现
基于文件系统的文档存储，适合开发和本地部署
"""

import json
from dataclasses import asdict
from pathlib import Path
from typing import BinaryIO, Optional, Dict, Any, List
from io import BytesIO

from services.infra.storage.base import DocumentStore, DocumentMetadata


class LocalDocumentStore(DocumentStore):
    """
    本地文件系统文档存储
    将文档存储在本地文件系统中，元数据使用 JSON 文件存储
    """

    def __init__(self, base_path: str = "./data/documents"):
        """
        初始化本地存储

        Args:
            base_path: 存储根目录
        """
        self.base_path = Path(base_path)
        self.files_dir = self.base_path / "files"
        self.meta_dir = self.base_path / "meta"

        # 确保目录存在
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.meta_dir.mkdir(parents=True, exist_ok=True)

    def _get_file_path(self, document_id: str) -> Path:
        """获取文档存储路径"""
        return self.files_dir / f"{document_id}"

    def _get_meta_path(self, document_id: str) -> Path:
        """获取元数据存储路径"""
        return self.meta_dir / f"{document_id}.json"

    async def upload(
        self,
        file: BinaryIO,
        filename: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> DocumentMetadata:
        """
        上传文档到本地存储

        Args:
            file: 文件二进制流
            filename: 原始文件名
            metadata: 自定义元数据，可包含 document_id 用于指定文档ID

        Returns:
            上传后的文档元数据
        """
        import uuid
        import time

        # 优先使用外部传入的 document_id（从 metadata 中提取），否则生成新的
        metadata = metadata or {}
        # 复制 metadata 避免修改原始对象，并提取 document_id
        custom_meta = {k: v for k, v in metadata.items() if k != 'document_id'}
        document_id = metadata.get('document_id') or str(uuid.uuid4())

        # 读取文件内容
        content = file.read()
        file_size = len(content)

        # 推断 content_type
        content_type = self._infer_content_type(filename)

        # 保存文件
        file_path = self._get_file_path(document_id)
        with open(file_path, 'wb') as f:
            f.write(content)

        # 创建元数据
        created_at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        doc_metadata = DocumentMetadata(
            document_id=document_id,
            filename=filename,
            content_type=content_type,
            size=file_size,
            created_at=created_at,
            updated_at=created_at,
            custom_meta=custom_meta
        )

        # 保存元数据
        meta_path = self._get_meta_path(document_id)
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(asdict(doc_metadata), f, ensure_ascii=False, indent=2)

        return doc_metadata

    async def download(self, document_id: str) -> BinaryIO:
        """
        从本地存储下载文档

        Args:
            document_id: 文档ID

        Returns:
            文件二进制流

        Raises:
            FileNotFoundError: 文档不存在
        """
        file_path = self._get_file_path(document_id)

        if not file_path.exists():
            raise FileNotFoundError(f"文档不存在: {document_id}")

        with open(file_path, 'rb') as f:
            content = f.read()

        return BytesIO(content)

    async def delete(self, document_id: str) -> bool:
        """
        删除本地存储的文档

        Args:
            document_id: 文档ID

        Returns:
            是否删除成功
        """
        try:
            # 删除文件
            file_path = self._get_file_path(document_id)
            if file_path.exists():
                file_path.unlink()

            # 删除元数据
            meta_path = self._get_meta_path(document_id)
            if meta_path.exists():
                meta_path.unlink()

            return True
        except Exception as e:
            print(f"[Error] 删除文档失败: {document_id}, {str(e)}")
            return False

    async def get_metadata(self, document_id: str) -> Optional[DocumentMetadata]:
        """
        获取文档元数据

        Args:
            document_id: 文档ID

        Returns:
            文档元数据，不存在则返回None
        """
        meta_path = self._get_meta_path(document_id)

        if not meta_path.exists():
            return None

        try:
            with open(meta_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return DocumentMetadata(**data)
        except Exception as e:
            print(f"[Error] 读取元数据失败: {document_id}, {str(e)}")
            return None

    async def list_documents(
        self,
        prefix: Optional[str] = None,
        limit: int = 100,
        offset: int = 0
    ) -> List[DocumentMetadata]:
        """
        列出本地存储的文档

        Args:
            prefix: 前缀过滤（文件名前缀）
            limit: 数量限制
            offset: 偏移量

        Returns:
            文档元数据列表
        """
        results = []

        # 获取所有元数据文件
        meta_files = sorted(self.meta_dir.glob("*.json"))

        for meta_file in meta_files:
            try:
                with open(meta_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                # 前缀过滤
                if prefix and not data.get('filename', '').startswith(prefix):
                    continue

                results.append(DocumentMetadata(**data))
            except Exception as e:
                print(f"[Warning] 读取元数据文件失败: {meta_file}, {str(e)}")
                continue

        # 分页
        return results[offset:offset + limit]

    async def exists(self, document_id: str) -> bool:
        """
        检查文档是否存在

        Args:
            document_id: 文档ID

        Returns:
            是否存在
        """
        file_path = self._get_file_path(document_id)
        return file_path.exists()

    def _infer_content_type(self, filename: str) -> str:
        """
        根据文件名推断 content type

        Args:
            filename: 文件名

        Returns:
            MIME type
        """
        ext = Path(filename).suffix.lower()

        content_types = {
            '.pdf': 'application/pdf',
            '.doc': 'application/msword',
            '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            '.html': 'text/html',
            '.htm': 'text/html',
            '.txt': 'text/plain',
            '.md': 'text/markdown',
        }

        return content_types.get(ext, 'application/octet-stream')

    def get_file_path(self, document_id: str) -> str:
        """
        获取文件在本地文件系统的路径
        用于本地处理（如直接解析PDF）

        Args:
            document_id: 文档ID

        Returns:
            文件路径
        """
        return str(self._get_file_path(document_id))
