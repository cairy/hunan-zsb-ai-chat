# 更新记录

## v1.19 (2026-05-04) - 聊天链路编排拆分（无 ChatOrchestrator / TurnPipeline）

- **入口**：[`ChatFacade`](backend/services/domain/chat/facade.py) 仅做校验与委托；[`json_turn.py`](backend/services/domain/chat/turn/json_turn.py)、[`stream_turn.py`](backend/services/domain/chat/turn/stream_turn.py) 分载 JSON 与 SSE 全链路。
- **共用阶段**：[`session_setup.py`](backend/services/domain/chat/turn/session_setup.py)（原 prelude）、[`intent_router.py`](backend/services/domain/chat/turn/intent_router.py)（原 `pipeline.py`，暴露 `run_resolve` / `execute_ai_completion`）。
- **依赖注入**：[`api/application.py`](backend/api/application.py) `app.state.chat_runtime_deps`，[`api/deps.py`](backend/api/deps.py) `ChatRuntimeDepsDep`；[`api/routes/chat.py`](backend/api/routes/chat.py) 无 Handler 类。
- **类型**：[`TurnOutcome`](backend/services/domain/chat/types.py) 与 `ChatRuntimeDeps` 等同域类型集中在 `types.py`。
- **删除**：`orchestrator.py`、`turn/pipeline.py`、`turn/prelude.py`、`turn/stream_executor.py`（逻辑由上述文件承接）。

## v1.18 (2026-05-04) - 后端代码质量改造与文档对齐

- **RAG 命名**：`knowledge_facade.py` → [`context_builder.py`](backend/services/core/rag/context_builder.py)（`RagContextBuilder` / `RagContextSnapshot`）；chunk 级合并与过滤 → [`result_filter.py`](backend/services/core/rag/result_filter.py)（`ResultFilterService`，与 `core/postprocess` 字符串清洗区分）。
- **knowledge 子模块**：`_excerpts` 等同包文件改为 `excerpt.py`、`budget.py`、`reorder.py`、`chunk_filter.py`、`text_strip.py`；包 [`__init__.py`](backend/services/knowledge/__init__.py) 明示对外仅 `KnowledgeService`。
- **结构化查表配置**：[`query_profiles.py`](backend/services/domain/zsb/query_profiles.py) 自 `infra/` 迁至 `domain/zsb/`；`validate_structured_query_profiles_file` 同步迁移。
- **services 目录树**：根下现为 `domain/`、`core/`、`infra/`、`knowledge/`、`errors.py`（与仓库一致）；已移除文档中过时的 `services/rag`、`services/retrieval`、`dialog_routing` 等独立包描述。
- **聊天结构化执行**：`execute_structured_single` 直接返回 `QueryResult`；`TurnOutcome` / `TurnExecutionResult` 已删除遗留字段 `new_state`。

## v1.17 (2026-05-02) - 删除 `turn_execution` / `chat_pipeline` 与文档对齐

- **收束执行层**：已删除 `services/turn_execution/`（RAG 薄封装内联至 [`domain/chat/turn/execute/rag.py`](backend/services/domain/chat/turn/execute/rag.py)）；已删除 `services/chat/turn/chat_pipeline.py`，单轮决策以 `run_resolve` 为准（**v1.19 起**见 [`intent_router.py`](backend/services/domain/chat/turn/intent_router.py)）。
- **文档**：本节目录树、4.2.2 主链说明、开发者速查表与历史条目中与上述路径不一致处已改正；结构化查表表述改为 `execute/structured` + [`domain/structured/dispatcher.py`](backend/services/domain/structured/dispatcher.py) 的 `dispatch()` + [`infra/storage/zsb_table.py`](backend/infra/storage/zsb_table.py)。

## v1.16 (2026-05-02) - 单轮决策文件合并与文档对齐

- **chat turn**（历史快照）：原先拆在多文件里的「resolve + 分派」曾收进 `chat_pipeline.py`（`resolve_chat_turn`）。**v1.17** 起入口曾为 facade + orchestrator + pipeline；**v1.19** 起见 [更新记录 v1.19](#v119-2026-05-04---聊天链路编排拆分无-chatorchestrator--turnpipeline)。落库与打点辅助仍在 [`_turn_helpers.py`](backend/services/domain/chat/turn/_turn_helpers.py)。

## v1.15 (2026-04-29) - knowledge 包模块化与文档对齐

- **knowledge 拆分**：[`KnowledgeService`](backend/services/knowledge/service.py) 保留门面与对外符号；资格/日程/考试科目摘录、块预算、重排与 RAG 块过滤等实现迁至同包 [`text_strip.py`](backend/services/knowledge/text_strip.py)、[`excerpt.py`](backend/services/knowledge/excerpt.py)、[`budget.py`](backend/services/knowledge/budget.py)、[`reorder.py`](backend/services/knowledge/reorder.py)、[`chunk_filter.py`](backend/services/knowledge/chunk_filter.py)（v1.18 起文件名去掉下划线前缀，见 v1.18 更新记录）。
- **协作约定**：Cursor 规则 [`.cursor/rules/workspace-conventions.mdc`](.cursor/rules/workspace-conventions.mdc) 明确配置为 **`backend/config/` 包**（无单文件 `backend/config.py`），入口见 `typed_settings` / `validation` / `env` / `app` 等子模块。

## v1.14 (2026-04-28) - services 全局分层重构（retrieval/knowledge/intent）

- **retrieval 编排拆分**（历史）：检索流水线与 chunk 级后处理自 `services/retrieval` 等路径收敛；**现状**见 [`RetrievalService`](backend/services/core/rag/retrieval.py)、[`search_pipeline.py`](backend/services/core/rag/search_pipeline.py)、[`result_filter.py`](backend/services/core/rag/result_filter.py)。
- **向量接口收口**：`VectorStore` 实现于 [`infra/vector/chroma.py`](backend/services/infra/vector/chroma.py)、[`milvus.py`](backend/services/infra/vector/milvus.py)（以仓库为准），业务层禁止直访向量库私有成员。
- **knowledge 边界收紧**：[`KnowledgeService`](backend/services/knowledge/service.py) 不暴露 raw retrieval 句柄；统计与向量重置经 `RetrievalCoreService`；[`DocumentManagementService.reset_vector_store`](backend/services/knowledge/documents_admin.py) 委托门面。（同包启发式子模块 v1.15 拆分、v1.18 去掉文件名 `_` 前缀，门面仍在 `service.py`。）
- **intent 语义解耦**（历史）：通用 JSON 意图与考试科目 pending 等；**现状**见 [`domain/intent/`](backend/services/domain/intent/)（如 [`exam_pending.py`](backend/services/domain/intent/exam_pending.py)、[`llm_backend.py`](backend/services/domain/intent/llm_backend.py)）。
- **zsb 文案导出收敛**：[`domain/zsb/messaging/__init__.py`](backend/services/domain/zsb/messaging/__init__.py) 显式导出，减少边界漂移。
- **架构护栏测试**：新增 [`backend/tests/test_services_global_architecture.py`](backend/tests/test_services_global_architecture.py) 校验"不访问私有向量字段、不使用 import *、knowledge 不暴露 raw retrieval 句柄"。

## v1.13 (2026-04-28) - backend/services 一次到位重构（chat turn / routing / retrieval 协作）

- **chat turn 五段式落地**（历史）：当时入口为 `ChatTurnFacade` + `turn_orchestrator`；resolve 等曾并入 `chat_pipeline.py`（该文件已于 v1.17 删除）。**v1.19** 起线上入口为 [`ChatFacade`](backend/services/domain/chat/facade.py) + [`json_turn`](backend/services/domain/chat/turn/json_turn.py) / [`stream_turn`](backend/services/domain/chat/turn/stream_turn.py) + [`intent_router`](backend/services/domain/chat/turn/intent_router.py)；执行与 RAG 细分见 [`domain/chat/turn/`](backend/services/domain/chat/turn/)（`ai_completion`、`rag_prompt_builder`、`answer_cache` 等）；RAG/整合逻辑见 [`execute/`](backend/services/domain/chat/turn/execute/)。旧 `services/chat/` 包已删除。
- **handler 收口**（历史）：独立 `handlers/chat_handler.py` 曾合并进 `api/routes/chat.py`；**v1.19** 起路由仅依赖注入 `ChatRuntimeDeps` 并调用 `ChatFacade`，无 Handler 类。
- **routing 与 intent 解耦**（历史）：曾以独立 `dialog_routing` / `intent_understanding` 包承载；**现状**主链意图与级联在 [`domain/intent/`](backend/services/domain/intent/)（如 [`pipeline.py`](backend/services/domain/intent/pipeline.py)、[`resolve.py`](backend/services/domain/intent/resolve.py)）。
- **zsb 分派收口**：结构化查表经 [`domain/structured/dispatcher.py`](backend/services/domain/structured/dispatcher.py) 与各 `resolve()`；编排侧由 [`domain/chat/turn/execute/structured.py`](backend/services/domain/chat/turn/execute/structured.py) 调用 `dispatch()`（旧 `StructuredIntentDispatcher` / `query_service` 已删除）。
- **retrieval/knowledge/rag 协作重构**（历史路径）：`RetrievalCoreService` 与 RAG 上下文组装现位于 [`services/core/rag/retrieval.py`](backend/services/core/rag/retrieval.py) 与 [`context_builder.py`](backend/services/core/rag/context_builder.py)（原独立 `services/rag`、`services/retrieval` 包已收敛）；熔断见 [`circuit_breaker.py`](backend/services/core/rag/circuit_breaker.py)。
- **回归验证**：后端测试 `129 passed`，覆盖 chat turn 契约、路由意图、检索阈值与 RAG prompt 关键链路。

## v1.12 (2026-04-28) - FastAPI 路由扁平化与 CORS

- **routes**：无参路由改为模块级 `router`（`chat`、`health`）；`knowledge` 拆 `knowledge_public_router` / `knowledge_admin_router`；`zsb_admin_router` 使用 `prefix="/admin/zsb"` 与 router 级管理员鉴权；静态管理页仍用 [`create_admin_pages_router(Path)`](backend/api/routes/admin_zsb.py)。
- **CORS**：环境变量 `CORS_ALLOWED_ORIGINS` 经 [`typed_settings`](backend/config/typed_settings.py) 解析为列表，由 [`api/application.py`](backend/api/application.py) 传入 `CORSMiddleware`；生产环境为 `*` 时 [`validate_config`](backend/config/validation.py) 记录 warning。
- **配置**：以 `typed_settings` + 子模块常量 + `validate_config` 为准；`pydantic-settings` 为运行时加载实现。

## v1.11 (2026-04-28) - 后端结构二轮（清扫、门面、分包 shim、路由注入）

- **Bug / 清扫**：`reranker` 修复 `RerankedResult` 命名；移除死代码与冗余 import；`models/__init__.py` 明示 ORM 导出。
- **聊天链路**：`turn_prelude` + `json_turn` / `stream_turn` / `session_api` 与 `rag_turn.build_rag_payload`；RAG 检索经 **`KnowledgeService.search_for_rag`**，不再在业务层直写 `.retrieval.search`。
- **规则单源**：`domain/intent/zsb_routing.py`（已删除，功能由 `pipeline.py` 与 `patterns.py` 承接）、[`services/core/rag/signals.py`](backend/services/core/rag/signals.py) 等与 dialog 侧 `query_signals` 收敛结构化子类与考试科目问句判定。
- **分包重构**（历史快照）：早期根级 `services/rag`、`services/retrieval` 等与 `core` 并存；**现状**见 v1.18 目录树（`core/rag`、`infra`、`knowledge` 等）。
- **数据库**：[`services/infra/database.py`](backend/services/infra/database.py) 承载引擎与会话（原 `db_engine`）。
- **路由 / FastAPI 组装**：[`main.py`](backend/main.py) 仅 `load_env` + 日志后 [`create_app()`](backend/api/application.py)；依赖见 [`api/deps.py`](backend/api/deps.py)。后续迭代见 **v1.12**（模块级 router、知识库双路由、ZSB `prefix`、CORS 环境变量）。
- **配置**：结构化查表 YAML 路径与 `config.STRUCTURED_QUERY_PROFILES_PATH` / 环境变量对齐（详见 `.cursor/rules/workspace-conventions.mdc`）。

## v1.10 (2026-04-28) - 后端 services 分包（dialog_routing / zsb / chat）

- **`services.dialog_routing`**：原单体 `dialog_router.py` 拆为子包（`router`、`exam_subjects`、`zsb_table`、`policy_and_hints`、`types`）。
- **`services.domain.zsb`**：`ingest`、`admin_service`、`messaging`、`constants`；专本/结构化**信号**在当时由 `services.domain.intent.zsb_routing` 承载（该文件已删除，现由 `pipeline.py` / `patterns.py` 承接）。
- **`services.chat`**：`chat_orchestrator`、`turn_orchestrator`、`turn_orchestrator_dispatch` 迁入；新增 `rag_turn`、`stream_format`；`handlers/chat_handler` 削薄为编排与 HTTP 边界。
- **文档**：本节目录树、4.2.2.1、Cursor 规则 `workspace-conventions` 等与当时分包同步（意图实现后续已收至 `domain/intent/`）。

## v1.9 (2026-04-25) - 统一意图门与专本分派

- **编排**（历史表述）：单轮决策链为规则路由 → 可选 `INTENT_LLM` 短 JSON → 专本执行器或 RAG；与 `POST /chat`、`/chat/stream` 同链。**v1.19 起**入口见 `ChatFacade` → `json_turn` / `stream_turn` + `intent_router.run_resolve`。
- **意图级联**：`zsb_routing`（专本/结构化弱强信号）与同包 `resolution_pipeline`（YAML 句式 / 范例向量 / JSON 意图）；`INTENT_ROUTING_*`、`INTENT_ZYDK_BROAD_WEAK` 等见配置。
- **文档**：4.2.2.1 与目录树、更新记录与实现说明同步；实现细节以 [`domain/intent/`](backend/services/domain/intent/) 为准。

## v1.7 (2026-04-24) - 对话路由与省考结构化表

- **主链**：RAG/LLM 前增加 `services.dialog_routing`；`POST /chat` 可选返回 `dialog_state`（`pending` 时）；`metadata_json` 持久化查表状态。
- **省考表**：`zsb_*` + `ingest_zsb_data`；`ZSB_DEFAULT_SELF_SERVICE_URL` 无数据时引导。
- **4.1 目录树、数据层、Phase 4 Stage 1 勾选** 与实现同步；**流式**不携带 `dialog_state` 的说明（见 4.2.2.1、4.2.6）。

## v1.8 (2026-04-24) - ZSB 管理端与模型注释

- `zsb_data_models` 补充表/字段级 `description` 与说明。
- 脚本重命名 `ingest_zsb_data.py`；`POST /admin/zsb/sync` 等管理 API 与 `/admin/zsb` 页（Bearer 鉴权）；`static/admin/zsb.html` + `zsb.js`。

## v1.6 (2026-04-21) - Phase 4 Stage 5 工程优化

- **结构化日志**: `logging_config` + `python-json-logger`，请求 `X-Request-ID` 注入日志
- **统一错误体**: `AppHTTPException` / `ErrorCode`，业务错误 JSON 为 `code` + `message`
- **配置校验**: `validate_config()`，生产环境强制关键项与 Provider 相关变量
- **健康检查**: `/health` 增加 `vector_store` 状态（来自向量库 `health_check`）
- **工程化测试**: `pytest.ini`（asyncio）、`pytest-asyncio`、`backend/tests/test_stage5.py`、`test_provider_factory.py`；`aiohttp` 等按需

## v1.6 (2026-04-24) - SCF Web 函数入口与数据层

- **SCF Web 函数**：仓库内 `backend/scf_bootstrap` 与 [`tencent-cloud-deployment.md`](backend/docs/tencent-cloud-deployment.md) 以官方「启动文件 + Uvicorn:9000」为主路径，不再以生产 `TestClient` 转发为推荐。
- **外置关系库**：`get_engine()` 从 `get_settings().database_url` 建连；SQLite 时按 `database_check_same_thread` 传入 `connect_args`；PostgreSQL/MySQL 等见 `backend/.env.example` 与驱动说明。
- **测试**：`backend/tests/test_milvus_store.py`、`test_database_connect_args.py` 覆盖 Milvus 契约与连接参数。

## v1.5 (2026-04-20) - 定义与设计优化

- **提示词工程优化**:
  - 统一提示词模板为 Single Source of Truth（`config/prompts.py` 集中定义）
  - 明确产品定位：仅回答湖南省统招专升本政策
  - 新增非湖南问题统一拒答策略与文案（`OUT_OF_SCOPE_REPLY`）
  - 强化证据优先原则：检索不足时明确告知无法回答
  - 所有结论强制附加"以湖南省教育考试院/招生高校最新公告为准"兜底声明
- **上传文件溯源契约**:
  - 新增可溯源必填字段：`source_url`（来源链接）、`year`（年份）、`category`（类别）
  - 定义 `KNOWLEDGE_CATEGORIES` 枚举：`enrollment/exam/admission/scoreline/notice/other`
  - 地区 `region` 设为可选字段（非必填）
  - 上传接口增加完整字段校验与错误提示语义
- **架构对齐**: 消除 `chat_handler.py` 与配置包提示词定义的双轨漂移问题

## v1.4 (2026-04-20) - Phase 4 Stage 2 完成

- **知识库管理 API**: 新增 `/knowledge/upload`、`/knowledge/index/{doc_id}/status`、`/knowledge/documents`、`/knowledge/index/{doc_id}/reindex`、`/knowledge/documents/{doc_id}`
- **异步索引流程**: 上传后立即返回 `document_id`，后台任务执行索引并写回 `pending/processing/completed/failed` 状态
- **后台鉴权**: 管理接口采用 Bearer Token（`ADMIN_API_TOKEN`）
- **管理后台页面**: 新增 `/admin/knowledge` 页面，支持上传、列表、状态刷新、重建索引、删除
- **测试补充**: 增加 `backend/tests/test_knowledge_admin_api.py` 覆盖核心流程

## v1.3 (2026-04-20) - Phase 4 任务细化

- **Phase 4 详细规划**: 将优化完善阶段细化为 5 个 Stage（数据持久化、知识库管理、检索优化、云端 Provider、工程优化）
- **数据层设计**: 明确 SQLite + SQLModel + Repository 模式的持久化方案
- **管理后台接口**: 规划知识库文件上传、索引状态查询、重新索引、删除等完整 API
- **检索质量提升**: 补充查询重写、混合检索、MMR 多样性、重排序等技术项
- **云端实现清单**: Milvus/Zilliz 向量、`VECTOR_*` 配置与 SCF 依赖瘦身
- **代码已提交**: Phase 3 全部代码提交至 main 分支 (commit 754da84)

## v1.2 (2026-04-20) - Phase 3 完成

- **Provider 抽象层**: 新增 `DocumentStore`、`VectorStore`、`EmbeddingProvider` 抽象接口
- **本地运行支持**: 支持 Chroma (向量库) + BGE (本地模型) + 文件存储的纯本地部署
- **双模式架构**: 配置驱动切换本地/云端模式，业务代码零侵入
- **RAG 知识库**: 完整实现文档解析 -> 清洗 -> 切分 -> 向量化 -> 检索流程
- **流式响应**: SSE 流式输出，优化首字延迟体验
- **API 扩展**: 新增 `/chat/stream`、`/knowledge/stats` 端点
- **进度更新**: Phase 3 标记为已完成，进入 Phase 4 优化阶段

## v1.1 (2026-04-20)

- **架构调整**: 开发态以后端 **FastAPI + Uvicorn** 为主，便于本地与容器部署（与 v1.6 云侧 **SCF Web 函数 + 同套 Uvicorn/ASGI** 不矛盾）
- **技术栈更新**: LLM服务使用 OpenAI-compatible API（TokenHub），支持多种模型调用
- **存储方案**: Phase 2 使用文件存储(JSON)，便于快速开发和测试
- **API扩展**: 新增 `/health`、`/sessions`、`/quick-actions` 等端点
- **前端组件**: 补充 `navigation-bar` 组件文档
- **进度更新**: Phase 1、Phase 2 标记为已完成，进入 Phase 3 开发阶段

## v1.0 (2025-01)

- 初始架构设计文档
- 规划五阶段开发计划
