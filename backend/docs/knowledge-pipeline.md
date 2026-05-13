# 知识库构建流程

## 1. 文档处理流水线

```
原始文档 → 文档解析 → 文本清洗 → 智能切分 → 向量化 → 入库索引
```

| 阶段 | 工具/方法 | 说明 |
|------|----------|------|
| 文档解析 | PyPDF2 / python-docx / BeautifulSoup | 支持PDF/Word/HTML |
| 文本清洗 | 正则表达式 + NLP清洗 | 去除页眉页脚、修复OCR错误 |
| 智能切分 | 递归字符切分 + 语义切分 | 保持段落完整性，chunk大小500-1000字 |
| 向量化 | `LocalEmbedding`（BGE）等配置的 `EmbeddingProvider` | 维度与集合 schema 一致 |
| 入库索引 | Chroma 或 Milvus | 稠密向量写入；**Milvus 新 schema** 另由 Function BM25 维护 `bm25_sparse`（**Chroma** 侧由 `bm25_index` 在进程内维护关键词臂） |

## 2. 文档切分策略

```python
class DocumentChunker:
    def __init__(self):
        self.chunk_size = 800        # 目标块大小
        self.chunk_overlap = 100     # 重叠区域，保持上下文
        self.separators = ["\n\n", "\n", "。", "；"]  # 优先级分隔符

    def chunk(self, text: str) -> List[Chunk]:
        """
        语义感知的递归切分
        1. 优先按段落切分
        2. 段落过长则按句子切分
        3. 确保每个chunk有完整语义
        """
        chunks = []
        current_chunk = ""

        for paragraph in text.split("\n\n"):
            if len(current_chunk) + len(paragraph) < self.chunk_size:
                current_chunk += paragraph + "\n\n"
            else:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                current_chunk = paragraph + "\n\n"

        if current_chunk:
            chunks.append(current_chunk.strip())

        return chunks
```

## 3. 知识库更新流程

```
新增政策 → 文档上传 → 异步处理 → 人工审核 → 发布上线
```

- **触发方式**：管理后台上传 / 定时抓取官方站点
- **处理模式**：异步队列，避免阻塞
- **审核机制**：关键政策变更需人工确认
- **版本管理**：支持文档版本追溯

## 4. 管理端 API

- `POST /knowledge/upload`：支持 PDF/Word/TXT 上传（异步索引）
- `GET /knowledge/documents`：分页列出所有文档
- `POST /knowledge/index/{doc_id}/reindex`：重新处理文档
- `DELETE /knowledge/documents/{doc_id}`：删除文档及向量
