# 开发计划与路线图

## Phase 1: 基础框架（已完成）

- [x] 前端UI框架搭建 - 微信小程序原生框架，Skyline渲染引擎
- [x] 消息组件开发 - ChatMessage、ChatInput、QuickActions组件
- [x] 后端基础结构 - FastAPI + Python，Uvicorn服务器
- [x] API接口定义 - RESTful API设计，OpenAPI文档自动生成

## Phase 2: 核心功能（已完成）

- [x] **LLM服务封装** - 完成 `llm_service.py`，支持OpenAI-compatible API（TokenHub）
- [x] **基础问答流程** - 接入真实混元API调用，支持Mock降级模式
- [x] **会话管理实现** - 文件存储方案（Session/Message模型 + SessionManager/MessageStore）
- [x] **前端联调** - API层对接，支持会话创建、消息发送、历史记录
- [x] **数据模型** - Session、Message完整数据模型，支持Token追踪和延迟统计
- [x] **快捷语句** - 5个预设快捷问题，支持动态配置

## Phase 3: 知识库与本地运行模式（已完成）

**核心目标**：实现 Provider 抽象层架构，支持本地/云端双模式部署的 RAG 知识库系统

### Stage 1: Provider 抽象层搭建
- [x] 抽象接口定义 - `DocumentStore`、`VectorStore`、`EmbeddingProvider` 抽象基类
- [x] Provider 工厂 - `ProviderFactory` 配置驱动的实例创建
- [x] 本地文档存储 - `LocalDocumentStore` (文件系统)
- [x] 本地向量存储 - `ChromaStore` (ChromaDB)
- [x] 本地 Embedding - `LocalEmbedding` (BGE-large-zh-v1.5)
- [x] 配置扩展 - `config` 包添加 Provider 相关 typed 字段

### Stage 2: 文档处理流水线
- [x] 文档解析器 - `DocumentParser` 支持 PDF/Word/HTML/TXT
- [x] 文本切分器 - `TextChunker` 语义感知切分，chunk大小800字
- [x] 文本清洗器 - `TextCleaner` OCR纠错、页码去除、空白规范化
- [x] 数据模型 - `Document`、`KnowledgeChunk` 数据模型
- [x] 索引流水线 - `IndexingPipeline` 文档解析 -> 清洗 -> 切分 -> 向量化 -> 入库

### Stage 3: RAG 检索服务
- [x] 检索服务 - `RetrievalService` 向量检索 + 重排序 + 阈值过滤
- [x] 知识服务 - `KnowledgeService` RAG流程整合、上下文构建
- [x] 聊天路由 + `ChatRuntimeDeps` + `ChatFacade` — RAG 增强的问答流程
- [x] Prompt 工程 - RAG 增强的系统提示词模板

### Stage 4: 流式响应
- [x] LLM 流式支持 - `llm_service.py` 添加 `chat_completion_stream`
- [x] 流式处理器 - `StreamHandler` SSE 事件流处理
- [x] API 端点 - `/chat/stream` SSE 端点
- [x] 知识库统计 - `/knowledge/stats` 接口

**双模式部署支持**：
- 本地模式：`VECTOR_PROVIDER=local`，Chroma + 本地目录，零云端向量依赖
- 云端向量：`VECTOR_PROVIDER=cloud`，`MilvusVectorStore` + `VECTOR_MILVUS_*`；`requirements-scf.txt` 中 `pymilvus` 与 **Milvus 2.6.x** 客户端线对齐
- **混合检索与 BM25**（`HYBRID_ENABLED` + `RetrievalService` → `HybridRetrievalService`，RRF）
  - **Chroma**：`services/infra/vector/bm25.py`（`BM25Index`）与 `chroma.py` 内嵌索引实现进程内倒排 + BM25 式打分，与 `content` 同步；不依赖 Chroma 内置与 Milvus 同构的 Function 管线。
  - **Milvus / Zilliz**：**新建** collection 的 schema 含 `content`（`enable_analyzer`）+ 稀疏列 `bm25_sparse` + `FunctionType.BM25`（写入时由服务端生成稀疏向量，`search_bm25` 对 `bm25_sparse` 以**查询原文**检索）。**在引入该 schema 之前已存在且仅稠密向量的旧 collection** 无 `bm25_sparse` 时，运行时检测后 `VectorStore.supports_bm25()` 为 `false`（打日志），混合检索仅稠密一臂；需**换 `VECTOR_COLLECTION_NAME` 或迁移重索引**才能启用云端全文 BM25。
  - **退化行为**：`supports_bm25` 为 `false` 或 BM25 无命中时，与纯向量**余弦分尺度**对齐，避免单臂 RRF 与阈值异常（见 `hybrid.py` 中 `HybridRetrievalService`）。
- **启动就绪**：`main.py` 的 `lifespan` 在 `validate_config` 与关系型 `create_tables` 之后调用 `ProviderFactory.ensure_vector_store_ready()`（内部 `VectorStore.ensure_ready()`）；失败记日志、不强制退出，与 SQL 初始化策略一致。

## Phase 4: 优化完善（进行中）

### Stage 1: 数据持久化
- [x] 关系型数据库 - `DATABASE_URL`（含 SQLite 默认）与 `main.py` / `services/infra/database` 建表
- [x] SQLModel - 业务会话/消息/文档等（见 `models/db_models` 等）与 **`zsb_data_models`（省考 fact）**
- [x] 省考清单 ETL 与 `ZsbDataRepository` - 同步脚本同库；查表经 **`domain/structured`** 与各 `resolve()` + 仓储（**Alembic 独立迁移**仍为可选，未作强制）
- [x] 启动初始化 - 应用启动时 `create_all` 注册表结构（以代码为准；生产外置库见部署文档 `connect_args` 说明）
- [ ] Document/Session 等**专用 Alembic 版本链** - 视团队需要再引入（当前以 ORM 建表为主）

### Stage 2: 知识库管理后台
- [x] 文件上传接口 - `/knowledge/upload` 支持 PDF/Word/TXT 上传（异步索引）
- [x] 索引状态查询 - `/knowledge/index/{doc_id}/status` 查询处理进度
- [x] 文档列表接口 - `/knowledge/documents` 分页列出所有文档
- [x] 重新索引接口 - `/knowledge/index/{doc_id}/reindex` 重新处理文档
- [x] 删除文档接口 - `/knowledge/documents/{doc_id}` 删除文档及向量
- [x] 管理后台页面 - 简单的 Web UI 管理知识库（可选）

### Stage 3: 检索质量优化
- [x] 查询重写 - `QueryRewriter`（`query_rewriter.py`），`RetrievalService` 中可配置开关
- [x] 混合检索 - `hybrid.py`（`HybridRetrievalService`）：向量 + BM25（RRF）；Chroma 用进程内 `BM25Index`；Milvus 新 collection 用 Function BM25，**旧 collection 无 `bm25_sparse` 时仅向量臂**；无 BM25 结果时与纯向量分尺度一致
- [x] MMR 多样性 - `RetrievalService._search_with_diversity()`（`DIVERSITY_ENABLED` 等）
- [x] 重排序 - `Reranker` / Cross-Encoder（`RERANK_ENABLED`）
- [x] 检索结果过滤 - 向量检索 `filters`（年份/地区/类别等，随 `VectorStore` 能力）
- [ ] 召回阈值调优 - 依线上数据持续调整 `RETRIEVAL_SCORE_THRESHOLD` 等

### Stage 4: 云端向量与部署
- [x] Milvus / Zilliz 向量存储 - `MilvusVectorStore`（`VECTOR_PROVIDER=cloud`，`pymilvus` 仅 `requirements-scf.txt`）
- [x] 文档存储仅本地目录 - `LocalDocumentStore`（COS 已移除）
- [x] 百炼 / DashScope 远程嵌入（`EMBEDDING_PROVIDER=dashscope`，见 `services/embedding/dashscope_embedding.py` 与 `.cursor/rules/workspace-conventions.mdc`）
- [x] 环境变量示例 - `backend/.env.example`（`VECTOR_MILVUS_*`，无 `TENCENT_*` / `VECTOR_DB_URL`）
- [x] 云端部署文档 - `backend/docs/tencent-cloud-deployment.md`（**SCF Web 函数** + `scf_bootstrap` + Uvicorn:9000 + Milvus/Zilliz 为主；关系库可外置）

### Stage 5: 工程优化（已完成）
- [x] 日志结构化 - `logging_config.setup_logging()`，stdout 单行 JSON（依赖 `python-json-logger`），每条日志含 `request_id`（可由请求头 `X-Request-ID` 传入或由中间件生成）
- [x] 错误处理完善 - `AppHTTPException` + `ErrorCode`（`backend/api/exceptions.py`），HTTP 业务错误体为 `{"code": "<枚举>", "message": "<说明>"}`（不再包在 `detail` 内）
- [x] 配置验证 - `config.validate_config()` 在应用 `lifespan` 启动时调用；`ENVIRONMENT=production` 时缺 `LLM_API_KEY` / `ADMIN_API_TOKEN` 将阻止启动；`VECTOR_PROVIDER=cloud` 时校验 `VECTOR_MILVUS_*`；非生产环境仅 `warning`
- [x] 健康检查扩展 - `GET /health` 为异步，包含 `database` 与 `vector_store`（来自 `KnowledgeService.get_stats()`，状态：`connected` / `degraded` / `error`）

**Stage 5 约定摘录**

| 项目 | 说明 |
|------|------|
| 虚拟环境 | 推荐置于**项目根目录** `.venv`，依赖：`pip install -r backend/requirements-local.txt` |
| 日志字段 | `asctime`、`name`、`levelname`、`message`、`request_id`（JSON 对象，便于日志平台解析） |
| 错误码 | 见 `ErrorCode` 枚举（如 `BAD_REQUEST`、`UNAUTHORIZED`、`KNOWLEDGE_UPLOAD_INVALID`、`NOT_FOUND` 等） |

`GET /health` 响应示例：

```json
{
  "status": "ok",
  "service": "chat-service",
  "database": "connected",
  "vector_store": {
    "status": "connected",
    "vector_count": 12,
    "score_threshold": 0.5
  }
}
```

### 待办与路线图

**云端向量 / 混合检索（当前结构，保持不强制「本地=云端同实现」）**

- [x] **Milvus Function BM25（新 collection）**：`milvus_store` 在**新建** collection 时建 `content`（`enable_analyzer`）+ `bm25_sparse` + `FunctionType.BM25` + 稀疏索引；`search_bm25` 走稀疏字段、查询为**原文**。说明见 [Zilliz Full Text Search](https://docs.zilliz.com/docs/full-text-search) / [Milvus Function](https://milvus.io/api-reference/pymilvus/v2.6.x/MilvusClient/Function/Function.md)。
- [x] **Chroma 进程内 BM25**：`bm25_index.py` + `chroma_store`，与「云端稀疏 BM25」**目标一致**（混合里多一条关键词臂），**实现位置不同**（应用内存 vs 向量库侧），属刻意分工。
- [ ] **仅稠密向量的旧 Milvus collection**：无 `bm25_sparse` 时自动 `supports_bm25=False`；若生产需全文臂，**换 `VECTOR_COLLECTION_NAME` 并全量重索引**或按 `docs/plans/2026-04-22-scf-bailian-zilliz-hunyuan.md` 做迁移。退化为仅稠密时行为见 `hybrid.py`。

## Phase 5: 上线准备（计划中）

- [ ] 测试覆盖 - 单元测试、集成测试、端到端测试
- [ ] 缓存策略 - Redis 缓存热点问题和会话数据
- [ ] 内容安全 - 敏感词检测、腾讯天御 API 接入
- [ ] 限流防护 - 基于 Redis 的滑动窗口限流
- [ ] 监控告警 - 错误率、接口响应时间、API 可用性
- [ ] 文档完善 - 使用文档、API 文档、运维手册
- [ ] 小程序审核 - 准备资质材料，提交微信审核
- [ ] 正式发布 - 生产环境部署，灰度发布策略
