# 统招专升本政策 AI 问答微信小程序 - 架构设计文档

## 1. 项目概述

### 1.1 项目背景
开发一款面向统招专升本考生的免费政策咨询微信小程序，通过AI技术提供即时、准确的政策解答和个人信息查询服务。

### 1.2 核心功能
- **AI政策问答**：基于知识库的精准政策解答
- **个人信息查询**：考生信息、成绩、录取状态查询（预留）
- **快捷提问**：预设常见问题快捷入口
- **对话历史**：支持多轮对话和上下文理解

### 1.3 设计目标
- **准确性**：基于官方政策文档，避免AI幻觉
- **实时性**：秒级响应用户提问
- **易用性**：简洁直观的移动端交互体验
- **可扩展性**：支持后续功能迭代和知识库更新

---

## 2. 系统架构

### 2.1 整体架构图

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              用户层 (User Layer)                              │
│                         微信小程序 (WeChat Mini Program)                      │
├─────────────────────────────────────────────────────────────────────────────┤
│                              接入层 (Access Layer)                            │
│                      微信网关 → API Gateway → FastAPI                        │
├─────────────────────────────────────────────────────────────────────────────┤
│                              服务层 (Service Layer)                           │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐    │
│  │ 聊天+路由     │  │ 知识检索/表  │  │   用户服务    │  │   流式服务    │    │
│  │ Chat+RAG+ZSB │  │ RAG + SQLite │  │  User Mgmt   │  │  Streaming   │    │
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────┘    │
├─────────────────────────────────────────────────────────────────────────────┤
│                          Provider 抽象层 (Provider Layer)                      │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌────────────┐ │   │
│  │  │  Document  │  │   Vector   │  │  Embedding │  │  Session   │ │   │
│  │  │   Store    │  │   Store    │  │  Provider  │  │   Store    │ │   │
│  │  └─────────────┘  └─────────────┘  └─────────────┘  └────────────┘ │   │
│  │         │                │                │               │          │   │
│  │  ┌──────┴──────┐  ┌──────┴──────┐  ┌──────┴──────┐      │          │   │
│  │  │ Local File │  │Chroma/Milvus│  │ BGE/OpenAI  │      │          │   │
│  │  │  (local)   │  │ local/cloud │  │  /ollama    │      │          │   │
│  │  └─────────────┘  └─────────────┘  └─────────────┘      │          │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
├─────────────────────────────────────────────────────────────────────────────┤
│                              模型层 (Model Layer)                             │
│              腾讯混元大模型 API (OpenAI-compatible / TokenHub)               │
├─────────────────────────────────────────────────────────────────────────────┤
│                              数据层 (Data Layer)                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐                        │
│  │   知识库     │  │ 会话+省考表   │  │ 会话降级(JSON) │                        │
│  │ Chroma/      │  │  SQLite/DB  │  │  可选兼容      │                        │
│  │ Milvus       │  │  + zsb_*    │  │               │                        │
│  └──────────────┘  └──────────────┘  └──────────────┘                        │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 技术栈选型

| 层级 | 技术选型 | 说明 |
|------|----------|------|
| 前端 | 微信小程序原生框架 | Skyline渲染引擎，Glass-Easel组件框架 |
| 后端 | FastAPI + Python | 高性能异步Web框架，支持本地开发和云部署 |
| Web服务器 | Uvicorn | ASGI服务器，支持异步请求处理 |
| AI模型 | 腾讯混元大模型 API (OpenAI-compatible) | 通过TokenHub调用混元API，支持多种模型 |
| **Provider层** | **抽象接口 + 工厂模式** | **Phase 3新增：支持本地/云端双模式部署** |
| **向量数据库** | **Chroma（local）/ Milvus·Zilliz（cloud）** | **`VECTOR_*` + `pymilvus`（云函数见 `requirements-scf.txt`）** |
| **混合检索 BM25** | **Chroma：进程内 `bm25_index`；Milvus：服务端 `FunctionType.BM25`（`bm25_sparse`）** | **统一经 `HybridRetrievalService`（RRF）；见下文「向量库与混合检索」** |
| **Embedding** | **BGE-large-zh (local) / openai·ollama（占位未实现）** | **不再内置腾讯混元嵌入 Provider** |
| **文档存储** | **本地文件系统（`STORAGE_PROVIDER=local`）** | **COS 已移除；后续可扩展 S3/MinIO** |
| 数据存储 | SQLModel | 会话/消息/文档/知识块经 SQLModel ORM 持久化到关系库（`DATABASE_URL`）；纯数据结构（`Document`、`KnowledgeChunk`）在 `services/core/document/types.py` 与 `services/infra/vector/types.py` |
| 缓存 | 腾讯云 Redis | 会话缓存、热点问题缓存（Phase 4启用） |
| 监控 | 腾讯云 CLS + 小程序数据分析 | 日志收集、性能监控 |

---

## 3. 前端架构

前端基于微信小程序原生框架（Skyline 渲染引擎），单页面聊天应用。详细设计见 [docs/frontend.md](docs/frontend.md)。

**关键边界**：前端通过 HTTP 调用后端 `POST /chat` 与 `POST /chat/stream`，本地保存 `session_id`。

---

## 4. 后端架构

### 4.1 后端项目结构

**若下表与仓库实际目录不一致，以 `backend/services/` 及子包为准；** 更新目录后请同步改正本节树形或于 [backend/README.md](backend/README.md) 指向最新布局。

```
backend/
├── main.py                              # FastAPI 入口：`create_app()` 见 api/application.py，导出 `app` 供 uvicorn `main:app`
├── api/
│   ├── application.py                   # create_app：lifespan、中间件、路由、静态资源
│   ├── deps.py                          # Depends（DocumentManagementService、ChatRuntimeDeps、DB 会话、上传目录等）
│   ├── exceptions.py                    # AppHTTPException / ErrorCode
│   ├── routes/                          # 各模块路由；chat.py 注入 ChatRuntimeDeps，委托模块级 execute_json_turn / execute_stream_turn（无 Handler 类）
│   └── schemas/                         # 请求/响应 Pydantic 模型：chat / health / zsb 与 routes 下同名域对应；知识库可后续补 knowledge.py
├── config/                              # 配置分包；业务代码直引子模块，包 __init__ 不 re-export
├── requirements-local.txt               # Python 依赖（本地 / Docker 全量）
├── requirements-scf.txt                 # Python 依赖（腾讯云函数精简）
├── scf_bootstrap                        # 腾讯云 Web 函数启动脚本（Uvicorn 0.0.0.0:9000，见 tencent-cloud-deployment.md）
├── services/
│   ├── domain/                          # 领域编排（当前线上聊天主链）
│   │   ├── chat/
│   │   │   ├── types.py                 # ChatRuntimeDeps / TurnOutcome / TurnExecutionResult / LLMServicePort
│   │   │   ├── facade.py                # 模块级 execute_json_turn / execute_stream_turn：校验入参，委托 json_turn / stream_turn
│   │   │   └── turn/
│   │   │       ├── session_setup.py    # prelude：会话解析、幂等、写 user 行（含 _compress_history）
│   │   │       ├── intent_router.py    # run_resolve：意图识别与 DATA_QUERY/KNOWLEDGE_QUERY/HYBRID 分派
│   │   │       ├── json_turn.py        # POST /chat：四阶段单库事务（prelude→resolve→execute→persist）
│   │   │       ├── stream_turn.py      # POST /chat/stream：短事务 prelude+resolve 后流式生成与二次落库
│   │   │       ├── ai_completion.py / rag_prompt_builder.py / trace_helpers.py / …
│   │   │       ├── formatter.py         # 结构化查表结果格式化
│   │   │       ├── rag.py               # RAG 单轮执行（HYBRID 合并）
│   │   │       ├── structured.py        # 结构化查表执行
│   │   ├── intent/                      # resolve_intent；三级流水线（patterns.py / pipeline.py / llm_backend.py）、slot_detection.py（缺槽注册表）
│   │   ├── structured/                  # 省考表查询分派（dispatcher + 各 resolve）
│   │   └── zsb/                         # ingest、query_profiles.py（结构化查表 YAML）、messaging/
│   ├── core/                            # 纯算法与模型侧：RAG / LLM / 嵌入 / 文档解析 / 答案后处理
│   │   ├── document/                    # 解析、清洗、切块、markdown_preprocess
│   │   ├── postprocess/                 # 答案清洗与 prompt 预算（字符串级，与 core/rag/result_filter 区分）
│   │   ├── rag/                         # retrieval、search_pipeline、hybrid、indexing、rewrite、reranker、signals、circuit_breaker、context_builder、result_filter、exam_chunks
│   │   ├── llm/、embedding/             # LLM 与嵌入 Provider
│   │   └── …                            # 其余以仓库为准
│   ├── infra/                           # DB、鉴权、工厂、HTTP 会话 API、向量与文档存储
│   │   ├── database.py
│   │   ├── auth.py
│   │   ├── factory.py
│   │   ├── session/
│   │   │   └── api.py
│   │   ├── storage/
│   │   └── vector/
│   ├── knowledge/                       # KnowledgeService 门面；摘录/预算/重排/过滤见同包无下划线模块名
│   │   ├── service.py
│   │   ├── text_strip.py
│   │   ├── excerpt.py
│   │   ├── budget.py
│   │   ├── reorder.py
│   │   ├── chunk_filter.py
│   │   └── documents_admin.py
│   └── errors.py                        # 共享异常类型
├── repositories/
│   └── zsb_data_repo.py                 # 省考 fact 表写入/查询
├── models/
│   ├── __init__.py                      # 导出 ORM 模型（SessionModel/MessageModel/DocumentModel/KnowledgeChunkModel，见 db_models）
│   ├── db_models.py                     # SQLModel ORM（会话/消息/文档/知识块等）
│   └── zsb_data_models.py               # 省考 zsb_* 与 dataset 元数据
├── services/core/document/types.py      # 纯数据结构 Document（索引流水线使用）
├── services/infra/vector/types.py       # 纯数据结构 KnowledgeChunk（向量存储使用）
├── scripts/
│   ├── README.md                        # 脚本说明（含 ingest_zsb 用法）
│   └── ingest_zsb_data.py               # 拉取/写入省考清单到 DATABASE_URL
├── static/admin/
│   ├── index.html / app.js              # 知识库管理
│   ├── zsb.html / zsb.js                # 省考 ZSB 元数据与同步
│   └── …
└── .env                                 # 本地环境变量配置
```

### 4.2 API 接口设计

#### 4.2.1 健康检查接口

**GET /health**

响应体：
```json
{
  "status": "ok",
  "service": "chat-service"
}
```

#### 4.2.2 聊天接口

**推荐集成方式（会话）**：以**聊天**为主链，**不必**先调 `POST /sessions`。客户端在本地保存 `session_id` 即可；首条或后续消息直接调 `POST /chat` 或 `POST /chat/stream`，`session_id` 可**省略或为空**。若本地 `session_id` 在服务端已不存在、已过期或已关闭，服务端会在**同一次请求内**自动新建会话并落库、继续回答；响应中返回有效 `session_id`，在「替换了客户端原先失效的 id」时带 `session_replaced: true`。`POST /sessions` 为**可选**，适用于需要提前建号、单独写入元数据、或与纯会话管理类客户端对接的场景。

**POST /chat**

请求体：
```json
{
  "message": "专升本报名时间是什么时候？",
  "session_id": "sess_xxx",           // 可选；不传或传空由服务端当次建会话
  "user_id": "user_xxx"               // 可选，用于用户追踪
}
```

响应体：
```json
{
  "session_id": "sess_xxx",
  "message_id": "msg_xxx",
  "answer": "根据最新政策，2025年专升本报名时间为3月1日至3月15日...",
  "sources": [],
  "usage": {
    "prompt_tokens": 512,
    "completion_tokens": 128,
    "total_tokens": 640
  },
  "created_at": "2025-01-15T10:30:00Z",
  "session_replaced": true,
  "dialog_state": { "pending": { "sub_kind": "...", "slots": {}, "missing": [] } }
}
```

其中 `session_replaced` 仅在「请求曾带非空但已失效的 `session_id` 且本次已换为新号」时出现；否则可省略（客户端以返回的 `session_id` 更新本地即可）。

`dialog_state` 为**可选**字段：当存在挂起查表（`pending` 非空）时，**响应体**常带 `dialog_state`；完整状态与 `SessionModel.meta['dialog_state']` 一致，其中还可含 `last_recognized_intent`（意图同句去重，依实现**未必**出现在 JSON 响应中）。无挂起时多不返回该字段。详见「4.2.2.1 对话路由与省考结构化表」。

**实现说明**：
- 主链：`POST /chat` 走 [`json_turn.run_json_turn`](backend/services/domain/chat/turn/json_turn.py)；`POST /chat/stream` 走 [`stream_turn.run_stream_turn`](backend/services/domain/chat/turn/stream_turn.py)。二者在 **`session_setup.run_user_turn_prelude`** 与 **`intent_router.run_resolve`**（[`intent_router.py`](backend/services/domain/chat/turn/intent_router.py)）上共用同一套 prelude / resolve；JSON 路径在同一 DB 会话内继续 **`execute_ai_completion`**（[`intent_router.py`](backend/services/domain/chat/turn/intent_router.py)）与落库，SSE 路径在 resolve 后释放连接再流式生成并以第二次短事务落库。顺序大致是：构建 **`IntentContext`**（历史摘要、上轮 `last_intent`）后调用 **`resolve_intent`**（[`pipeline.py`](backend/services/domain/intent/pipeline.py) 中 [`resolve_intent_pipeline`](backend/services/domain/intent/pipeline.py) 固定句式/范例向量 → 必要时 [`LlmJsonIntentBackend`](backend/services/domain/intent/llm_backend.py) JSON 意图后端，开关见 `INTENT_*` 配置）；再按 `IntentType` 分支 **`DATA_QUERY` / `KNOWLEDGE_QUERY` / `HYBRID`** 查省考表或走知识库检索 + 主模型。结构化查表由 **[`domain/chat/turn/structured.py`](backend/services/domain/chat/turn/structured.py)** 经 [`domain/structured/dispatcher.py`](backend/services/domain/structured/dispatcher.py) 的 `dispatch()` 与各 `resolve()` 衔接仓储；用户可见长文案见 [`domain/zsb/messaging/`](backend/services/domain/zsb/messaging/)。底层表操作亦见 [`repositories/zsb_data_repo.py`](backend/repositories/zsb_data_repo.py)。会话元数据（如 `last_recognized_intent`）写在 `SessionModel.meta`；有 **`pending`**（缺槽补问）时会关掉首轮问题缓存，避免和澄清轮串台。意图识别系统完整说明见 [`backend/docs/intent-system.md`](backend/docs/intent-system.md)。
- RAG 与 `sources` 行为与 Phase 3 一致；`sources` 在无检索命中时可为空数组。
- 当 API 不可用时可降级为 Mock 回答；会话/消息默认持久化在配置的关系库中（如 SQLite，见 `DATABASE_URL`）。

#### 4.2.2.1 对话路由与省考结构化表

面向「政策条文」与「可枚举的官方清单类数据」采用不同处理路径：

| 能力 | 说明 |
|------|------|
| **政策问答** | 意图为 **`KNOWLEDGE_QUERY`**（或 **`HYBRID`** 中的 RAG 部分）时，由编排层调用主模型，系统 prompt 经 **`KnowledgeService` RAG** 组装（向量/混合检索与 `build_rag_snapshot` 见 `core/rag` 与 `knowledge/service.py`）。 |
| **查表** | 意图为 **`DATA_QUERY`** / **`HYBRID`** 中含结构化子问题时：由 [`intent_router`](backend/services/domain/chat/turn/intent_router.py) 直接调用 `dispatch()` → 各 **`domain/structured/*.resolve()`**，经 **`ZsbDataRepository`** 读 `zsb_*` 表；**用户可见长文案**在 **[`domain/zsb/messaging`](backend/services/domain/zsb/messaging/)** 统一拼装。槽位未齐时由 [`slot_detection.py`](backend/services/domain/intent/slot_detection.py) 检测缺失槽位并生成补槽话术；结构化路径查无本地数据时不回落 RAG。 |
| **弱口语 + 专本表** | [`pipeline.py`](backend/services/domain/intent/pipeline.py) 中 [`resolve_intent_pipeline`](backend/services/domain/intent/pipeline.py) / [`resolve_intent`](backend/services/domain/intent/resolve.py) 识别 `zydk` 与 `zkzy_hint` 等槽位后走 **`zydk` resolve**；开关与模型参数见 `INTENT_*`（`typed_settings`、`.env.example`）。 |
| **无本地数据** | 分场景说明（未配置 dataset、表空、有表无匹配行、仅 zydk 等），并引导至 **`ZSB_DEFAULT_SELF_SERVICE_URL`**（见 `config/app.py` / `backend/.env.example`）。 |

**数据与脚本**：`zsb_*` 表由 SQLModel 建表，清单通过 `backend/scripts/ingest_zsb_data.py` 拉取/写入**同一** `DATABASE_URL` 库；详见 `backend/scripts/README.md`。**新环境首次部署**若需查表能力，需在服务可读的数据库上执行该脚本，否则只会有自助链接提示。

**管理端**（与知识库管理同 `ADMIN_API_TOKEN`）：`GET /admin/zsb` 为静态页；`GET/PUT /admin/zsb/datasets` 维护标题与自助说明 URL；`GET /admin/zsb/ingest-runs` 查看最近同步；`POST /admin/zsb/sync` 入队后台拉数（`202`，`body.target` 为 `all` 或单路，见 `run_sync_by_target`）。路由直接使用 `ZsbDataRepository`，不再经薄包装层。

**知识库路由**：[`api/routes/knowledge.py`](backend/api/routes/knowledge.py) 导出 `knowledge_public_router`（如 `GET /knowledge/stats`，无需管理员 Token）与 `knowledge_admin_router`（`prefix="/knowledge"`，router 级 `Depends(verify_admin_token)`，覆盖上传/列表/索引/重置等）。`DocumentManagementService` 与上传目录仍经 [`api/deps.py`](backend/api/deps.py) 注入（服务实例挂在 [`api/application.py`](backend/api/application.py) `create_app()` 的 `app.state`，目录来自 `get_knowledge_upload_dir` → `get_settings().knowledge_upload_dir`）。

**与流式接口**：`/chat/stream` 的 SSE `start` 事件当前**不携带** `dialog_state` 字段，状态仍以服务端会话 `metadata_json` 为准；需要客户端直读 `dialog_state` 的集成可优先用 `POST /chat`，或后续在流式 `start`/`end` 中扩展约定。

**开发者速查（线上主链：[`facade.py`](backend/services/domain/chat/facade.py) → [`json_turn.py`](backend/services/domain/chat/turn/json_turn.py) / [`stream_turn.py`](backend/services/domain/chat/turn/stream_turn.py) → [`intent_router.run_resolve`](backend/services/domain/chat/turn/intent_router.py)；意图见 [`domain/intent/`](backend/services/domain/intent/)；RAG 单轮执行见 [`domain/chat/turn/rag.py`](backend/services/domain/chat/turn/rag.py)；结构化查表见 [`domain/structured/`](backend/services/domain/structured/)）**：

| 符号 | 作用 |
|------|------|
| `run_resolve`（[`intent_router.py`](backend/services/domain/chat/turn/intent_router.py)） | 单轮决策：`resolve_intent` → 按 `DATA_QUERY` / `KNOWLEDGE_QUERY` / `HYBRID` 查表、整合或交给上层 `execute_ai_completion` / 流式生成。 |
| `run_json_turn` / `run_stream_turn` | HTTP JSON 与 SSE 的单轮编排入口（幂等锁仅在 JSON 路径）。 |
| `execute_rag_single` / `execute_rag_with_merge`（[`turn/rag.py`](backend/services/domain/chat/turn/rag.py)） | 检索 + 生成（及 HYBRID 与 `merge_output`）；原 `services/turn_execution` 已删除，逻辑内联于此。 |

#### 4.2.3 创建会话接口

**说明**：与 4.2.2 节「推荐集成方式（会话）」一致，本接口为**可选**；主流程由聊天端点在需要时自动建会话。

**POST /sessions**

请求体：
```json
{
  "user_id": "user_xxx",               // 可选
  "metadata": {}                       // 可选，会话元数据
}
```

响应体：
```json
{
  "session_id": "sess_xxx",
  "created_at": "2025-01-15T10:30:00Z",
  "expired_at": "2025-02-14T10:30:00Z"  // 默认30天后过期
}
```

#### 4.2.4 获取会话消息接口

**GET /sessions/{session_id}/messages?limit=100&offset=0**

响应体：
```json
{
  "session_id": "sess_xxx",
  "messages": [
    {
      "message_id": "msg_1",
      "role": "user",
      "content": "专升本报名时间？",
      "created_at": "2025-01-15T10:29:00Z"
    },
    {
      "message_id": "msg_2",
      "role": "assistant",
      "content": "根据最新政策...",
      "sources": [],
      "created_at": "2025-01-15T10:30:00Z"
    }
  ],
  "total": 2
}
```

若 URL 中的 `session_id` 在服务端已无效，响应会返回**新**的 `session_id`、空 `messages`，并带 `session_replaced: true`；客户端应更新本地 `session_id` 后再拉或再聊。

#### 4.2.5 获取快捷语句配置

**GET /quick-actions**

响应体：
```json
[
  { "id": "1", "label": "报名时间", "query": "专升本报名时间是什么时候？", "icon": "📅" },
  { "id": "2", "label": "报名条件", "query": "专升本报名需要什么条件？", "icon": "📝" },
  { "id": "3", "label": "考试科目", "query": "专升本考试科目有哪些？", "icon": "📚" },
  { "id": "4", "label": "录取流程", "query": "专升本录取流程是怎样的？", "icon": "🎯" },
  { "id": "5", "label": "分数线", "query": "专升本往年录取分数线是多少？", "icon": "📊" }
]
```

#### 4.2.6 流式聊天接口（Phase 3）

**POST /chat/stream**

SSE (Server-Sent Events) 流式响应，优化首字延迟

前端接入策略（推荐）：
- **会话**：与上文「推荐集成方式（会话）」相同——以发消息为主，不强制先建会话；留意 `start` 中 `session_id` 与可选 `session_replaced` 并回写本地。
- 主链路优先使用 `/chat/stream` 做增量渲染；
- 当客户端不支持 chunk 事件、SSE 返回异常或网络失败时，自动回退到 `/chat`；
- 回退链路保持相同响应结构，保证页面渲染逻辑一致（含 `session_id` / 可选 `session_replaced`）。**若需 `dialog_state` 字段**（见 4.2.2.1），当前以 **`POST /chat` 的 JSON 响应** 为准；流式 `start` 未携带该字段。

事件类型：
- `start`: 开始事件，包含 `session_id`；若本请求替换了失效 id，可含 `session_replaced: true`
- `sources`: 知识来源（RAG检索结果）
- `delta`: 文本片段，逐字返回
- `error`: 错误事件
- `end`: 结束事件，包含 usage 统计

响应示例：
```
event: start
data: {"session_id": "sess_xxx", "timestamp": "2025-01-15T10:30:00Z"}

event: sources
data: {"sources": [{"chunk_id": "...", "title": "...", "snippet": "...", "score": 0.85}]}

event: delta
data: {"content": "根据"}

event: delta
data: {"content": "2025年"}

event: end
data: {"usage": {"prompt_tokens": 512, "completion_tokens": 128}, "latency_ms": 850}
```

#### 4.2.7 知识库统计接口（Phase 3）

**GET /knowledge/stats**

响应体：
```json
{
  "status": "ok",
  "stats": {
    "vector_count": 1500,
    "health_status": "healthy",
    "score_threshold": 0.5
  }
}
```

### 4.3 核心服务实现

#### 4.3.1 LLM 服务封装

`LLMService` 基于 OpenAI 兼容客户端封装，支持腾讯混元等任意 OpenAI-compatible API。实现见 `services/core/llm/`。

#### 4.3.2 知识服务

`KnowledgeService` 为 RAG 检索门面，不暴露底层 retrieval 句柄。实现见 `services/knowledge/service.py`，同包子模块见 `services/knowledge/` 目录。

#### 4.3.3 Provider 抽象层

通过 `ProviderFactory` 配置驱动创建实例，支持本地/云端双模式。接口定义见 `services/infra/vector/base.py`、`services/infra/storage/base.py`、`services/core/embedding/base.py`。配置见 `backend/.env.example`。

| 维度 | 本地模式 | 云端向量模式 |
|------|----------|--------------|
| Vector DB | Chroma | Milvus / Zilliz |
| 混合检索 BM25 | 进程内 `bm25_index` | 服务端 `FunctionType.BM25`（仅新 collection） |
| Embedding | BGE 本地 | DashScope 等远程 |
| 配置切换 | `VECTOR_PROVIDER=local` | `VECTOR_PROVIDER=cloud` |

#### 4.3.4 提示词工程

提示词工程统一在 `config/prompts.py` 单源定义，业务代码仅引用不内联。核心原则：
- **产品定位**：仅回答湖南省统招专升本政策相关问题
- **范围边界**：非湖南问题统一使用 `OUT_OF_SCOPE_REPLY` 拒答
- **证据优先**：检索不足时明确告知无法回答
- **兜底声明**：所有结论末尾附加"具体以湖南省教育考试院/招生高校最新公告为准"
- **RAG 增强**：基于检索上下文组装系统 prompt，强制引用政策来源

#### 4.3.5 RAG 检索链路

```
用户查询 → QueryRewriter（可选，含附件/规则/流程保护）
              ↓
     HybridRetrievalService.search
         ├→ 向量检索（Dense，COSINE）
         ├→ BM25 检索（Milvus sparse，若支持）
         └→ RRF 融合（vector_weight=0.85 / bm25_weight=0.15）
              ↓
     apply_adaptive_threshold（relative 0.35 + floor 0.10 + min_results=3）
              ↓
     rerank_results（Cross-Encoder → SimpleReranker fallback）
              ↓
     result_filter_service.apply（跨 chunk 去重/裁剪）
              ↓
     KnowledgeService.build_context（同 section 分组合并 → 预算分配 → 摘录）
```

**注意**：`QueryRewriter` 对含「附件」「规则」「流程」的查询保留原语义，避免「湖南省统招专升本」前缀稀释特定文档引用。阈值与调优说明见 `backend/.env.example`。

#### 4.3.6 检索质量评估

使用 `backend/tests/eval/golden_set.py` 中的 Golden Set 做回归测试，覆盖单主题、复合问题、附件指针、跨章节等 12 条查询：

```bash
cd backend && PYTHONPATH=. python scripts/eval_retrieval.py
```

当前基线（Zilliz Cloud + DashScope text-embedding-v4）：
- **recall@5 = 0.92**（11/12 命中）
- section_hit_rate = 0.63
- attachment_recalled = 0.60

诊断脚本：
- `scripts/eval_retrieval.py` — 完整 Golden Set 评估
- `scripts/debug_search_pipeline.py` — 单查询各阶段追踪（向量/hybrid/阈值）
- `scripts/test_embedding_similarity.py` — 查询与期望 chunk 的余弦相似度诊断

---

## 5. 数据存储设计

### 5.1 数据模型

#### 会话表 (Sessions)
```typescript
interface Session {
  session_id: string;           // 主键，UUID
  user_id?: string;             // 用户标识（可选）
  openid?: string;              // 微信OpenID
  title?: string;               // 会话标题（首条消息摘要）
  message_count: number;        // 消息数量
  created_at: Date;
  updated_at: Date;
  expired_at?: Date;            // 过期时间（默认30天）
  status: 'active' | 'archived' | 'deleted';
  metadata?: {                  // 扩展信息
    source: 'miniProgram';
    version: string;
  };
}
```

#### 消息表 (Messages)
```typescript
interface Message {
  message_id: string;           // 主键，UUID
  session_id: string;           // 外键，关联会话
  role: 'user' | 'assistant' | 'system';
  content: string;
  content_type: 'text' | 'markdown' | 'json';

  // AI回复特有字段
  sources?: Source[];           // 知识来源
  model?: string;               // 使用的模型
  tokens?: {                   // Token消耗
    prompt: number;
    completion: number;
    total: number;
  };

  // 状态追踪
  status: 'pending' | 'completed' | 'failed';
  latency_ms?: number;          // 响应延迟

  created_at: Date;
}

interface Source {
  document_id: string;
  chunk_id: string;
  title: string;
  snippet: string;
  relevance_score: number;
}
```

#### 知识库文档表 (Documents)
```typescript
interface Document {
  document_id: string;          // 主键
  title: string;                // 文档标题
  source_type: 'official' | 'faq' | 'guide';
  source_url?: string;          // 原始链接
  file_type: 'pdf' | 'doc' | 'html' | 'text';
  file_path?: string;           // 本地/挂载存储路径（DocumentStore）

  // 处理状态
  status: 'pending' | 'processing' | 'completed' | 'failed';
  chunk_count: number;          // 切分块数

  // 元数据
  publish_date?: Date;          // 发布日期
  effective_date?: Date;        // 生效日期
  region?: string;              // 适用地区
  year?: number;                // 年度

  created_at: Date;
  updated_at: Date;
}
```

#### 知识块表 (Chunks) - 向量数据库
```typescript
interface KnowledgeChunk {
  chunk_id: string;             // 主键
  document_id: string;           // 关联文档
  content: string;              // 文本内容
  vector: number[];            // 向量表示（768维）

  // 位置信息
  chunk_index: number;          // 块序号
  start_position: number;       // 起始位置
  end_position: number;         // 结束位置

  // 元数据（用于过滤）
  metadata: {
    document_title: string;
    source_type: string;
    region?: string;
    year?: number;
    category?: string;          // 类别：报名/考试/录取等
  };

  status: 'active' | 'inactive' | 'deprecated';
  created_at: Date;
}
```

### 5.2 存储选型（Phase 3）

| 数据类型 | Provider | 本地模式 | 云端向量（生产常见组合） |
|----------|----------|----------|-------------------------|
| **会话/消息** | SQLModel 等 | **SQLite（默认 `DATABASE_URL`）** 等 | **PostgreSQL / MySQL**（外置时见部署文档） |
| **省考清单** | 关系库 + ETL | **`zsb_*` 与 `DATABASE_URL` 同库**；`ingest_zsb_data.py` 同步 | 与业务库同实例或同连接串，发布前在可写库上跑 ingest |
| **知识向量** | `VectorStore` | **Chroma** | **Milvus / Zilliz** |
| **原始文档** | `DocumentStore` | **本地文件系统** | **本地目录或挂载卷** |
| **Embedding** | `EmbeddingProvider` | **BGE模型** | **与本地相同或后续 HTTP Provider** |
| 缓存数据 | - | - | 腾讯云 Redis (Phase 4) |
| 日志数据 | - | - | 腾讯云 CLS (Phase 5) |

**Provider 双模式优势**：
- **开发阶段**：使用本地模式，零配置启动，无需云服务账号
- **生产部署**：通过环境变量切换到腾讯云模式，享受托管服务
- **平滑迁移**：同一套代码，配置驱动切换，无需修改业务逻辑

**配置示例**：
```bash
# 本地开发模式（默认）
VECTOR_PROVIDER=local
EMBEDDING_PROVIDER=local
STORAGE_PROVIDER=local

# 云端向量（文档仍存本地路径；嵌入可按部署选择）
VECTOR_PROVIDER=cloud
VECTOR_MILVUS_URI=https://...
VECTOR_MILVUS_TOKEN=...
EMBEDDING_PROVIDER=local
STORAGE_PROVIDER=local
```

#### 5.2.1 存储实现

会话/消息/文档经 SQLModel ORM 持久化到配置的关系库（SQLite 默认，生产可选 PostgreSQL/MySQL）。早期文件存储方案（`SessionManager` / `MessageStore`）已移除。

### 5.3 向量索引设计

以下与 **[`config` 包](backend/config/__init__.py)** 聚合导出单源一致，运行与排障时以**环境变量 + 代码**为准，勿沿用历史示例名 `upgrade_policy_kb` 等。

| 项 | 配置 / API | 默认或说明 |
|----|------------|------------|
| 逻辑 collection 名 | `VECTOR_COLLECTION_NAME` | **`policy_kb`**（Chroma 与 Milvus 共用，除非在环境中改名） |
| Chroma 持久化目录 | `VECTOR_CHROMA_PERSIST_DIR` | `./data/chroma` |
| Milvus 逻辑 database | `VECTOR_DATABASE_NAME` | `default`（仅 `VECTOR_PROVIDER=cloud`） |
| 稠密向量维度 | `EMBEDDING_DIMENSIONS` 非空则强制；否则 `get_settings().embedding_output_dimension()`（或 `typed_settings.get_embedding_output_dimension()`） | 与 `EMBEDDING_PROVIDER`、`EMBEDDING_MODEL` 一致；`local` 默认模型 `BAAI/bge-large-zh-v1.5` 一般为 **768**；`dashscope` 未显式设维时推断为 **1024**；**以部署时解析结果为准** |

**稠密向量索引（与实现一致）**

- **Chroma**（`chroma_store`）：`get_or_create_collection(..., metadata={"hnsw:space": "cosine"})`。
- **Milvus**（`MilvusVectorStore`）：`embedding` 上优先 `AUTOINDEX` + `metric_type: COSINE`，失败则回退 `HNSW` + `COSINE`（`M: 16`, `efConstruction: 200`）；检索侧 `ef` 等见 [`services/infra/vector/milvus.py`](backend/services/infra/vector/milvus.py) 中 `search`。
- **BM25 稀疏**（仅 Milvus **新**建 collection）：`bm25_sparse` 上 `SPARSE_INVERTED_INDEX` 或 `AUTOINDEX`，`metric_type: BM25`（见 `milvus_store`）。

**说明**：当前实现**未**对 collection 做按 `year` 的**物理分区**；年份/地区等通过标量字段 + 过滤表达式完成，与旧版文档中 `partition_key` 示例不同。

---

## 6. 知识库构建流程

文档处理流水线：解析 → 清洗 → 切分 → 向量化 → 入库索引。详细流程与切分策略见 [backend/docs/knowledge-pipeline.md](backend/docs/knowledge-pipeline.md)。

管理端 API：`POST /knowledge/upload`（支持 PDF/Word/TXT，异步索引）、`GET /knowledge/documents`、`POST /knowledge/index/{id}/reindex`、`DELETE /knowledge/documents/{id}`。

---

## 7. 安全设计

### 7.1 数据安全

| 层面 | 措施 |
|------|------|
| 传输安全 | 全站HTTPS，TLS 1.3 |
| 存储安全 | 敏感字段加密（AES-256），数据库访问控制 |
| 密钥管理 | 腾讯云Secrets Manager，定期轮换 |
| 访问控制 | 云函数最小权限原则，IAM角色授权 |

### 7.2 内容安全

```python
class ContentSafetyFilter:
    """内容安全过滤"""

    async def check_query(self, query: str) -> SafetyResult:
        """检查用户输入"""
        # 1. 敏感词检测
        if self.contains_sensitive_words(query):
            return SafetyResult(blocked=True, reason="包含敏感内容")

        # 2. 腾讯天御文本审核API
        result = await tencent_content_security.check(query)
        if not result.is_safe:
            return SafetyResult(blocked=True, reason=result.risk_type)

        return SafetyResult(blocked=False)

    async def check_response(self, response: str) -> SafetyResult:
        """检查AI回复"""
        # 同样的审核流程
        pass
```

### 7.3 限流与防护

```python
# 基于Redis的滑动窗口限流
RATE_LIMITS = {
    "chat": {"requests": 20, "window": 60},      # 每60秒20次
    "session": {"requests": 100, "window": 3600}  # 每小时100次
}

async def rate_limit_check(user_id: str, endpoint: str) -> bool:
    key = f"rate_limit:{endpoint}:{user_id}"
    current = await redis.incr(key)
    if current == 1:
        await redis.expire(key, RATE_LIMITS[endpoint]["window"])
    return current <= RATE_LIMITS[endpoint]["requests"]
```

---

## 8. 性能优化

### 8.1 响应速度优化

| 优化点 | 策略 |
|--------|------|
| 向量检索 | HNSW 索引 + 分区过滤 |
| 模型调用 | AsyncOpenAI + 超时重试 |
| 首字延迟 | `/chat/stream` 流式输出 + 前端增量渲染 |
| 热点缓存 | 首轮问题内存 TTL 缓存 |

调参详情与成本估算见 [backend/docs/performance-tuning.md](backend/docs/performance-tuning.md)。

---

## 9. 部署与运维

生产部署基于腾讯云 SCF Web 函数，Uvicorn 监听 `0.0.0.0:9000`。完整部署步骤、环境变量、SSE 超时、外置关系库配置见 [backend/docs/tencent-cloud-deployment.md](backend/docs/tencent-cloud-deployment.md)。

可观测性：stdout 单行 JSON 日志，含 `request_id` + `trace_session_id` + 分阶段耗时打点。详见 [backend/docs/chat-observability.md](backend/docs/chat-observability.md)。

---

## 10. 开发计划

项目分五阶段迭代：基础框架 → 核心功能 → 知识库与本地运行模式 → 优化完善 → 上线准备。详细路线图与优先级评估见 [ROADMAP.md](ROADMAP.md)。

---

## 11. 风险与应对

| 风险 | 可能性 | 影响 | 应对措施 |
|------|--------|------|----------|
| 政策信息不准确 | 中 | 高 | 严格限定知识库范围，添加免责声明，人工审核机制 |
| 混元API不稳定 | 低 | 高 | 降级策略（返回缓存/提示稍后重试），多模型备选 |
| 小程序审核不通过 | 中 | 中 | 提前准备资质材料，避免敏感表述，预留审核时间 |
| 用户量超预期 | 低 | 中 | 云函数自动扩缩容，缓存优化，成本监控 |

---

## 12. 附录

### 12.1 相关链接
- [腾讯云函数文档](https://cloud.tencent.com/document/product/583)
- [腾讯混元大模型文档](https://cloud.tencent.com/document/product/1729)
- [微信小程序开发文档](https://developers.weixin.qq.com/miniprogram/dev/framework/)
- [Milvus 文档](https://milvus.io/docs)
- [Zilliz Cloud 文档](https://docs.zilliz.com/docs)

### 12.2 术语表
| 术语 | 说明 |
|------|------|
| RAG | Retrieval-Augmented Generation，检索增强生成 |
| SSE | Server-Sent Events，服务器推送事件 |
| HNSW | Hierarchical Navigable Small World，分层导航小世界算法 |
| Token | 大模型处理文本的最小单位 |
| Chunk | 文档切分后的文本片段 |

### 12.3 验收标准

提示词工程、上传接口与架构对齐的验收细则见 [backend/docs/acceptance-criteria.md](backend/docs/acceptance-criteria.md)。

---

*文档版本: v1.19*
*最后更新: 2026年5月4日*
*作者: AI Assistant*

---

## 更新记录

历史版本变更见 [CHANGELOG.md](CHANGELOG.md)。
