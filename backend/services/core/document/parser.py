"""
文档解析器
当前知识库仅支持 Markdown（.md / .markdown），按 UTF-8 文本读取。
"""

from pathlib import Path
from typing import Optional, Dict, Any
from dataclasses import dataclass


@dataclass
class ParsedDocument:
    """解析后的文档"""
    content: str
    title: Optional[str] = None
    metadata: Dict[str, Any] = None
    page_count: int = 0
    word_count: int = 0

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}
        self.word_count = len(self.content)


class DocumentParser:
    """
    文档解析器（Markdown 源文件）
    """

    SUPPORTED_EXTENSIONS = {'.md', '.markdown'}

    def parse(self, file_path: str) -> ParsedDocument:
        path = Path(file_path)

        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        ext = path.suffix.lower()
        if ext not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(f"不支持的文件格式: {ext}，仅支持 {', '.join(sorted(self.SUPPORTED_EXTENSIONS))}")

        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        return self._parse_text_content(content, path.name)

    def parse_bytes(self, content: bytes, filename: str) -> ParsedDocument:
        ext = Path(filename).suffix.lower()
        if ext not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(f"不支持的文件格式: {ext}，仅支持 {', '.join(sorted(self.SUPPORTED_EXTENSIONS))}")

        text = content.decode('utf-8', errors='ignore')
        return self._parse_text_content(text, filename)

    def _parse_text_content(self, text: str, filename: str) -> ParsedDocument:
        lines = text.split('\n')
        title = None

        for line in lines[:5]:
            stripped = line.strip()
            if stripped and len(stripped) < 100:
                title = stripped
                break

        if not title and filename:
            title = Path(filename).stem

        return ParsedDocument(
            content=text,
            title=title,
            metadata={'source_type': 'markdown'},
        )

    @classmethod
    def is_supported(cls, filename: str) -> bool:
        ext = Path(filename).suffix.lower()
        return ext in cls.SUPPORTED_EXTENSIONS
