"""知识服务包：RAG 上下文、索引与文档管理。

**对外**：从本包只应依赖 ``KnowledgeService``（``from services.knowledge import KnowledgeService`` 或 ``from services.knowledge.service import KnowledgeService``）。

**内部子模块**（实现细节，测试或高级用法可直引）：

- ``service`` — 门面与主流程
- ``text_strip`` — chunk 正文去掉 YAML front matter 与松散元数据行
- ``excerpt`` — 按问句类型截取资格/日程/考试科目等段落或表行采样
- ``budget`` — 各检索块的字符预算与再平衡
- ``reorder`` — 块顺序与问句相关的日程块剔除
- ``chunk_filter`` — 块效用分与进入 prompt 前的过滤
- ``documents_admin`` — 文档上传与索引进度（与 ``services.core.document`` 解析管道区分）
"""

from .service import KnowledgeService

__all__ = ["KnowledgeService"]
