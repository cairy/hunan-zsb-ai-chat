# 腾讯云部署指南

本文档介绍如何将湖南省统招专升本政策 AI 问答系统部署到腾讯云（SCF / 容器等），对话使用混元 TokenHub（OpenAI 兼容）；向量库使用 **Zilliz / Milvus**（`VECTOR_PROVIDER=cloud`）；政策文档二进制存储当前为 **本地目录**（`STORAGE_PROVIDER=local`，与函数包或挂载卷配合）。

## 配置命名约定（统一）

- 云端向量库使用 **Milvus / Zilliz**（`pymilvus`），环境变量为 `VECTOR_MILVUS_URI`、`VECTOR_MILVUS_TOKEN` 等（见 `backend/.env.example`）。
- 小程序非开发环境 API 地址统一使用 `API_BASE`。
- 文档、示例、测试与代码中的参数名必须一致更新，避免多套命名并存。

## 目录

1. [环境准备](#环境准备)
2. [服务配置](#服务配置)
3. [部署方式](#部署方式)
4. [配置切换指南](#配置切换指南)
5. [监控和日志](#监控和日志)
6. [常见问题](#常见问题)

---

## 环境准备

### 1. 腾讯云账号

- 访问 [腾讯云官网](https://cloud.tencent.com/) 注册账号
- 完成实名认证（个人或企业）

### 2. 开通云服务

需要开通以下服务：

| 服务 | 用途 | 链接 |
|------|------|------|
| Zilliz / Milvus | 云端知识库向量（`VECTOR_PROVIDER=cloud`） | [Zilliz Cloud](https://zilliz.com/cloud) 或自建 Milvus |
| 混元大模型 (TokenHub) | AI 对话服务（OpenAI 兼容） | [开通 TokenHub](https://cloud.tencent.com/product/hunyuan) |
| 访问管理 (CAM) | 获取 API 密钥（按需） | [访问 CAM](https://console.cloud.tencent.com/cam) |

### 3. 获取 API 密钥

在 [CAM 控制台](https://console.cloud.tencent.com/cam/capi) 创建 API 密钥：

1. 进入「访问密钥」→「API 密钥管理」
2. 点击「新建密钥」
3. 记录 **SecretId** 和 **SecretKey**（SecretKey 只显示一次，请妥善保存）

> **安全提示**：密钥拥有账号的所有权限，请勿泄露。生产环境建议使用 [子账号密钥](https://cloud.tencent.com/document/product/598/37140) 并配置最小权限。

---

## 服务配置

### 1. 配置 Zilliz Cloud / Milvus（云端向量）

1. 在 [Zilliz Cloud](https://zilliz.com/cloud) 创建集群（或部署自建 Milvus）。
2. 在控制台获取 **Public Endpoint** 作为 `VECTOR_MILVUS_URI`，**API Key** 作为 `VECTOR_MILVUS_TOKEN`。
3. 创建与嵌入维度一致的 **Collection**（名称与 `VECTOR_COLLECTION_NAME` 一致；若由应用在首次写入时建表，需与 `backend/services/vector/milvus_store.py` 中字段定义兼容）。若在控制台为 Collection 启用了 **Function**（如 [BM25 Function](https://docs.zilliz.com.cn/docs/function-and-model-inference)），需保证应用侧建表/写入/检索与 Zilliz 文档一致，否则以控制台 Schema 为准并改代码对齐。
4. `VECTOR_DATABASE_NAME` 一般为 `default`（与控制台一致）。
5. 依赖与协议：`requirements-scf.txt` 将 **`pymilvus` 约束在 2.6.x 线**（与 Zilliz 产品侧「兼容 Milvus 2.6.x」一致），请勿随意降级到 2.4 仅图省事。

#### 1.0 向量 Collection 结构变更（不向后兼容发版）

当 `backend/services/vector/milvus_store.py` 中 **Collection 字段定义**变更时，**不能**在同一 `VECTOR_COLLECTION_NAME` 下指望在线改列。必须二选一（或组合）：

1. 在 Zilliz / Milvus **删除**原业务 collection，让应用在下一次索引写入时按新 schema **自动建表**；或修改 `VECTOR_COLLECTION_NAME` 指向**新**集合名。
2. 部署新代码后，用管理端 **「重置向量库」** 对应 `POST /knowledge/vector-store/reset`（`Form`: `confirm=RESET`，需管理端 Bearer Token）清空向量侧；全库 **SQLite / 云数据库** 中 `documents` 表可 **整表清空/重建** 后重新上传，或保留行并对每条走 **「重建」** 以重灌向量。

本路径**不要求**与旧元数据中的 `year` / `region` / `category` 等字段做兼容读。

### 1.1 知识库索引进路（`indexing_pipeline` 与 SCF）

- [`index_file`](../services/indexing_pipeline.py) 对源文件使用 **`open(file_path, 'rb')`**，仅当路径在**运行该代码的机器**上可读时才适用（本机、Docker 卷、挂载了上传目录的容器/虚机）。**云函数默认无共享持久盘、路径不可假定存在**，不要指望「用户上传后」仍在同一本机路径可读。
- **在 SCF 或同类环境**：请使用已提供的 **`index_text`（直接传文本）**、或通过 API/网关把文件内容**读入后再索引**，避免在函数里依赖不存在的绝对路径。
- 索引流程里写入的 `file_path` 形如 **`local://{document_id}`**：表示在「当前配置的 `DocumentStore`」中引用该 `document_id`，是**逻辑 URI**，**不是**「仅 Chroma/仅本地开发」的暗示；在云端只要 `STORAGE_PROVIDER` 为 `local` 且路径配置正确，仍会把原文落在函数包可写或挂载的目录。更换对象存储等实现时，以对应存储的 URL/键为准。

### 2. 政策文档存储（本地）

云函数内将 `LOCAL_STORAGE_PATH` 指向**函数代码目录下可读写的子目录**，或通过挂载层 / 对象存储网关自行同步文件；应用代码不再内置 COS SDK。

### 2.1 省考清单（`zsb_*`）与 SQLite

对话中的**结构化查表**（如考试科目等）依赖与业务**同一** `DATABASE_URL` 中的 `zsb_*` 表。`DATABASE_URL` 为外置库（如 PostgreSQL）时，在**能访问该库**的环境执行一次或按需执行：

`python backend/scripts/ingest_zsb_data.py --all`

（脚本名中的 sqlite 为历史习惯；`DATABASE_URL` 指向什么库就写入什么库。）**未跑 ingest 时**，用户侧只会得到「未同步/引导至 `ZSB_DEFAULT_SELF_SERVICE_URL`」类提示，与 [`ARCHITECTURE.md`](../../ARCHITECTURE.md) 中 4.2.2.1 节一致。招生院校/专本等**「政策引用与列表条数」** 以 `backend/settings/structured_query_profiles.yaml` 为准，部署时可用 `STRUCTURED_QUERY_PROFILES_PATH` 指到替代文件。详见 [`scripts/README.md`](../scripts/README.md)。配置 `ADMIN_API_TOKEN` 时，还可在服务同域打开 **`/admin/zsb`** 调元数据、查看同步记录、入队 `POST /admin/zsb/sync`（见架构文档「管理端」段）。

### 2.2 CORS（浏览器 / 跨域前端）

若浏览器或 WebView 直连 API 域名，需配置 **`CORS_ALLOWED_ORIGINS`**（见 `backend/.env.example`）：`*` 表示任意 Origin；生产建议逗号分隔具体 Origin（如小程序合法域名、管理后台地址）。与 [`typed_settings`](../config/typed_settings.py) 中 `CORS_ALLOWED_ORIGINS` 解析一致，由 FastAPI `CORSMiddleware` 使用。纯服务端调用（无浏览器 Origin）可不关心此项。

### 3. 配置 TokenHub（混元大模型）

#### 获取 API Key

1. 进入 [TokenHub 控制台](https://console.cloud.tencent.com/tione/tokenhub)
2. 点击「创建 API 密钥」
3. 记录 **API Key**

#### 确认模型

- **对话模型**：`hunyuan-2.0-thinking-20251109` 或其他混元模型
- **Embedding 模型**：`hunyuan-embedding`

---

## 部署方式

### 方式一：腾讯云函数 SCF（可选）

适合调用波动明显且可接受冷启动的场景。当前项目含流式 SSE 与较重依赖，首版生产默认更推荐容器或轻量服务器。

**推荐形态（生产）**：[**Web 函数**](https://cloud.tencent.com/document/product/583/56126) + 仓库内 [`scf_bootstrap`](../scf_bootstrap) 用 **Uvicorn 监听 `0.0.0.0:9000`**，与本地/容器跑 FastAPI 的方式一致，**不需要** 在业务代码里写 `handler(event, context)`、也不应使用生产级的 `TestClient` 转发。

**备选形态**：若使用**事件型** HTTP 触发、必须把 API 网关的 `event` 转成 ASGI，再按腾讯云示例或 [Mangum](https://github.com/jordaneremieff/mangum) 等自行适配（`event` 与 AWS 并不完全一致，需实机验证）；本仓库不默认提供该路径。

#### 1. 准备代码包

在 **`backend` 目录下** 安装依赖并打 zip，使 **zip 根目录** 同时包含 `main.py`、`scf_bootstrap`、业务包等（与 [启动文件说明](https://cloud.tencent.com/document/product/583/56126) 一致）。

**一键脚本**（推荐，等价于下方手动命令）：

```bash
bash backend/pack.sh
# 输出：项目根目录下的 deployment.zip
```

脚本会清空并重建 `backend/vendor/`，再覆盖写入 `deployment.zip`，避免旧依赖残留。

**手动等价命令**：

```bash
cd backend

# 云函数仅用精简依赖；安装到 ./vendor 供运行时的 PYTHONPATH 使用
pip install -r requirements-scf.txt -t ./vendor

# 从 backend 根目录打包（根目录内即为 main.py、scf_bootstrap、services/…）
zip -r ../deployment.zip . \
    -x ".env" -x "data/*" -x "*/__pycache__/*" -x "*.pyc" \
    -x ".pytest_cache/*" -x ".mypy_cache/*" -x ".ruff_cache/*" -x "*.zip"
cd ..
# 得到项目根目录下的 deployment.zip
```

- **包体与层**：`pymilvus` 等依赖较大，可结合 SCF **层** 放 `vendor` 以控制主包体积；注意 [云函数单包/层大小与解压后限制](https://cloud.tencent.com/document/product/583) 以控制台为准。
- **`PYTHONPATH`**：[`scf_bootstrap`](../scf_bootstrap) 已将 ` vendor` 与代码根（`backend`）加入 `PYTHONPATH`；若你调整目录结构，需同步修改该脚本。

#### 1.1 静态管理端与上传目录

- 若需使用 [`/admin/knowledge` 与 `/admin/static`](../main.py) 管理端，打包时**须包含** `static/admin/**`（与 `main` 中 `admin_static_dir` 一致）；若 zip 中缺少该目录，管理页会 404。生产也可改为 **对象存储 + CDN 托管静态资源**，函数只提供 API。
- `KNOWLEDGE_UPLOAD_DIR` 在云函数中仅**可写路径**为 [`/tmp`](https://cloud.tencent.com/document/product/583/56126)（及平台允许的其他临时目录），勿写代码包内只读路径。

#### 1.2 Uvicorn 与依赖取舍

- **`requirements-scf.txt` 使用 `uvicorn`（不带 `[standard]`）**：少装 `uvloop`、`httptools` 等，减小包体与兼容风险；吞吐略低，对常见 JSON 与 SSE 通常可接受。
- 若使用**自定义镜像**部署且更看重并发性能，可自行改为 `uvicorn[standard]>=0.24.0` 后重新打包。

#### 2. 创建云函数

1. 进入 [SCF 控制台](https://console.cloud.tencent.com/scf)
2. 点击「新建」→ 函数类型选择 **Web 函数**（与事件型/普通函数区分）。
3. 配置（示例）：
   - **函数名称**：`upgrade-policy-chat`
   - **运行环境**：与 [`scf_bootstrap`](../scf_bootstrap) 中 `python3.9` 绝对路径一致（如 Python 3.9，见 [标准语言环境绝对路径](https://cloud.tencent.com/document/product/583/56126)）
   - **函数代码**：上传 `deployment.zip`（根目录含 `scf_bootstrap`）
   - **执行方法 / 启动**：Web 函数以 `scf_bootstrap` 为入口，**无需** 填写 `main.handler`
   - **内存**：1024 MB 起（依依赖与并发调整）
   - **超时时间**：需 **大于** 最长流式对话时间（见下方「SSE 与超时」），否则长回答会被中断

#### 3. 配置环境变量

在函数配置中添加：

```
ENVIRONMENT=production
STORAGE_PROVIDER=local
VECTOR_PROVIDER=cloud
EMBEDDING_PROVIDER=dashscope
EMBEDDING_MODEL=text-embedding-v4
EMBEDDING_API_KEY=your-dashscope-bailian-api-key
EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
EMBEDDING_DIMENSIONS=1024
EMBEDDING_TIMEOUT=60
LLM_API_KEY=your-tokenhub-api-key
LLM_BASE_URL=https://tokenhub.tencentmaas.com/v1
LLM_MODEL=hunyuan-2.0-thinking-20251109
VECTOR_MILVUS_URI=https://your-cluster.zillizcloud.com
VECTOR_MILVUS_TOKEN=your-zilliz-api-key
VECTOR_DATABASE_NAME=default
VECTOR_COLLECTION_NAME=policy_kb
ADMIN_API_TOKEN=your-admin-token
```

- **配置精简变更（2026-04）**：
  - RAG 上下文预算改为单参数：`RAG_CONTEXT_MAX_LENGTH`（默认 `2200`）。
  - 以下参数已下线，不再生效：`RAG_ELIGIBILITY_CONTEXT_EXTRA`、`RAG_EXAM_SUBJECT_VAGUE_SAMPLE_ROWS`、`RAG_EXAM_SUBJECT_NAMED_SAMPLE_ROWS`、`RAG_STRIP_ASSISTANT_HISTORY`、`RAG_ISOLATE_STANDALONE_USER_TURN`、`SCHEDULE_DOC_MERGE_*`、`EXAM_SUBJECTS_DOC_MERGE_*`、`RAG_CURRENT_USER_MESSAGE_ONLY`。
  - 数据库连接改为单入口：仅使用 `DATABASE_URL`（`DATABASE_PATH` 已下线）。
  - 嵌入侧 `EMBEDDING_OLLAMA_BASE_URL`、`EMBEDDING_OLLAMA_MODEL` 已移除（`ollama` provider 仍为预留未实现）。
- **问答路由口径变更（2026-04）**：
  - 考试科目与关键日程走结构化查询链路，不再回落 RAG。
  - RAG 模式固定仅传当前轮用户消息，不拼接多轮历史。
- **考试科目澄清链路（2026-04）**：
  - `exam_subjects` 挂起阶段启用候选绑定：进入“院校歧义”后仅在候选集内确认，不回到全库模糊匹配。
  - pending 语义解析复用 `INTENT_LLM_*`，但**规则优先**：用户明确输入院校代码时，不允许 `school_hint` 覆盖原文。
  - 连续无进展澄清会升级为“仅回复候选代码/完整校名”的强提示，避免重复循环。
- **RAG 嵌入与对话分离**：`EMBEDDING_API_KEY` 为阿里云百炼（与混元 `LLM_API_KEY` 无关）。Zilliz collection 的向量字段 **dim 必须与 `EMBEDDING_DIMENSIONS` 及百炼 `text-embedding-v4` 的 `dimensions` 参数一致**（如 1024）。百炼 [OpenAI 兼容 Embedding 说明](https://help.aliyun.com/zh/model-studio/embedding-interfaces-compatible-with-openai)。
- 若仍使用 **本机 sentence-transformers** 嵌入（`EMBEDDING_PROVIDER=local`），须保证 `get_embedding_output_dimension()` 与 collection dim 与索引时所用模型一致；云函数 SCF 默认依赖线通常不含本地大模型，**生产更常见为 `EMBEDDING_PROVIDER=dashscope` + 少量依赖包**。

#### 4. SSE 与超时（流式联调检查清单）

官方说明：[云函数 SSE 协议支持](https://cloud.tencent.com/document/product/583/90617)（Web 函数对 SSE 默认可用；**一次 SSE 连接**对应**一次**函数调用、**一实例同刻一条**长连接；响应多为 chunked）。

部署后建议至少验证：

| 检查项 | 说明 |
|--------|------|
| 函数超时 | 大于单轮流式可能的最长时间；TokenHub/混元与 RAG 耗时叠加 |
| API 网关/前端代理超时 | 若有，须与函数超时一致或更大，避免先断在网关 |
| 流式端点 | 见 `main` 中注册的 SSE/流式路由；用 `curl -H 'Accept: text/event-stream' 'https://…/你的路径'` 试跑 |
| 长连接与并发 | 多路 SSE 会拉起多实例；关注配额与限流（产品文档及控制台） |

**外置关系型数据库**：`DATABASE_URL` 指向云数据库时，在 `requirements-scf` 或层中**额外**加入 MySQL/PostgreSQL 等驱动，并保证 SCF 与数据库 **网络互通**（同 VPC/安全组），见 `backend/.env.example` 中注释。

**本地调试用 TestClient 转发**（**勿用于生产**）：仅在机器上无端口、需用 dict 式 `event` 模拟网关时，可在独立脚本中 `TestClient(app).request(...)`；生产请使用上文 **Web 函数 + scf_bootstrap**。

### 方式二：腾讯云容器服务 TKE（默认推荐）

适合需要高可用、稳定流式连接和后续横向扩容的场景，首版生产建议优先采用。

#### 1. 使用项目内 Dockerfile

项目已提供 `backend/Dockerfile`，可直接构建。

#### 2. 构建并推送镜像

```bash
# 登录腾讯云镜像仓库
docker login ccr.ccs.tencentyun.com --username=your-tencent-cloud-account-id

# 构建镜像
docker build -t ccr.ccs.tencentyun.com/your-namespace/upgrade-policy:latest .

# 推送镜像
docker push ccr.ccs.tencentyun.com/your-namespace/upgrade-policy:latest
```

#### 3. 部署到 TKE

1. 进入 [TKE 控制台](https://console.cloud.tencent.com/tke2)
2. 创建或选择集群
3. 创建 Deployment：
   - **镜像**：`ccr.ccs.tencentyun.com/your-namespace/upgrade-policy:latest`
   - **环境变量**：与 SCF 配置相同
   - **副本数**：2（保证高可用）
   - **服务**：创建 LoadBalancer 类型的 Service 暴露端口

### 方式三：轻量应用服务器（中小规模可选）

适合预算有限、访问量适中的场景。

#### 1. 购买服务器

1. 进入 [轻量应用服务器控制台](https://console.cloud.tencent.com/lighthouse)
2. 点击「新建」
3. 配置：
   - **地域**：就近选择
   - **镜像**：「应用镜像」→「宝塔 Linux 面板」或「纯净版 CentOS」
   - **套餐**：推荐 2 核 4G 或更高

#### 2. 部署应用

```bash
# SSH 连接到服务器
ssh root@your-server-ip

# 安装 Python 3.10
dnf install -y python3.10 python3.10-pip

# 克隆代码
cd /opt
git clone https://your-repo.git upgrade-policy
cd upgrade-policy/backend

# 安装依赖（与 Docker 一致：本地全量列表）
pip3.10 install -r requirements-local.txt

# 配置环境变量
export STORAGE_PROVIDER=local
export VECTOR_PROVIDER=cloud
# ... 其他环境变量

# 使用 systemd 或 supervisor 管理服务
```

#### 3. 配置 Nginx（可选）

```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

---

## 配置切换指南

### 从本地模式切换到云端模式

1. **备份本地数据**
   ```bash
   cp -r backend/data ./data-backup
   ```

2. **修改配置文件**
   编辑 `backend/.env`，参考 `backend/.env.example` 的生产模式段。

3. **安装依赖**
   ```bash
   cd backend
   pip install -r requirements-local.txt
   ```

4. **验证配置**
   ```bash
   python -c "from config.typed_settings import get_settings; s=get_settings(); print(s.storage_provider, s.vector_provider, s.embedding_provider)"
   # 典型输出: local cloud local
   ```

5. **校验生产配置**
   ```bash
   python -c "from config.validation import validate_config; validate_config(); print('config ok')"
   ```

6. **启动应用**
   ```bash
   python main.py
   ```

### 数据迁移

从本地 Chroma（`VECTOR_PROVIDER=local`）切换到云端 Milvus（`VECTOR_PROVIDER=cloud`）后，**必须重建向量索引**（向量后端与字段 schema 不同）：

```bash
cd backend
python scripts/reindex_documents.py --dry-run
python scripts/reindex_documents.py
```

重建完成后建议做最小联调：

```bash
curl -sS https://your-api-domain/health
curl -sS -X POST https://your-api-domain/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id":"","message":"请给我报名时间相关政策","user_id":"deploy_smoke"}'
```

### 考试科目澄清闭环回归（建议上线前执行）

```bash
# 1) 首轮泛问：应进入院校澄清
curl -sS -X POST https://your-api-domain/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id":"","message":"湖南省普通高校专升本各招生专业考试科目是什么","user_id":"exam_smoke"}'

# 2) 在同 session 补“湖南中医药大学 化学”：应返回院校二选一
# 3) 再补“10541”：应确认院校并进入“补专业”阶段，不得重复院校歧义提示
```

### 小程序合法域名与联调

1. 在微信公众平台小程序后台配置 `request` 合法域名（必须 HTTPS）。
2. 在 `miniProgram/utils/api.js` 配置统一生产域名：
   - `API_BASE`：体验版/正式版共用
3. 发版前在体验版验证：
   - `POST /chat`
   - `POST /chat/stream`
   - `GET /health`

---

## 监控和日志

### 1. 配置腾讯云 CLS 日志服务

1. 进入 [CLS 控制台](https://console.cloud.tencent.com/cls)
2. 创建日志集和日志主题
3. 配置日志采集（根据部署方式）：
   - **SCF**：自动集成，在函数监控中查看
   - **TKE**：安装 LogCollector 组件
   - **轻量服务器**：安装 LogListener

### 2. 设置告警

在 [腾讯云监控](https://console.cloud.tencent.com/monitor) 配置告警策略：

| 监控项 | 阈值 | 告警方式 |
|--------|------|----------|
| 函数错误率 | > 1% | 短信/邮件 |
| 函数响应时间 | P99 > 2000ms | 短信/邮件 |
| Milvus / Zilliz 集群负载 | 按云厂商建议 | 邮件 |

### 3. 性能监控

使用 [腾讯云 APM](https://console.cloud.tencent.com/monitor/performance) 监控应用性能：

- 接口响应时间分布
- 慢查询分析
- 依赖服务健康状态

---

## 常见问题

### Q: 如何切换回本地模式？

A: 修改 `.env` 文件：
```bash
STORAGE_PROVIDER=local
VECTOR_PROVIDER=local
EMBEDDING_PROVIDER=local
```

### Q: Milvus / Zilliz 连接失败？

A: 常见原因：
1. `VECTOR_MILVUS_URI` 是否与控制台「Connect」示例一致（含 `https://`）
2. `VECTOR_MILVUS_TOKEN` 是否过期或被轮换
3. 云函数出口 IP 是否被 Zilliz 网络策略拦截（按需加白名单）

### Q: 百炼嵌入或向量维度报错？

A: 排查步骤：
1. **`EMBEDDING_API_KEY`** 是否为百炼控制台有效 Key，且 **未与 `LLM_API_KEY` 混用**；`EMBEDDING_BASE_URL` 是否为 `https://dashscope.aliyuncs.com/compatible-mode/v1`（国际区可改为 `dashscope-intl` 等，见百炼文档）。
2. **维度**：Milvus / Zilliz 中该 collection 的 `dim` 与 **`EMBEDDING_DIMENSIONS`、索引构建所用模型** 三者一致；`text-embedding-v4` 单批最多 10 条，由应用内 `DashScopeEmbedding` 已分批处理。
3. 对话走混元时，若只失败在 Chat：再查 TokenHub 的 `LLM_API_KEY` 与 `LLM_BASE_URL`、配额等。

### Q: 如何选择部署方式？

| 场景 | 推荐方式 | 理由 |
|------|----------|------|
| 个人/测试 | 轻量服务器 | 成本低，控制灵活 |
| 中小规模生产 | 轻量服务器 / TKE | 对流式连接更稳定，便于排查与扩容 |
| 大规模/高可用 | TKE | 企业级高可用架构，便于做灰度与观测 |

---

## 参考链接

- [Milvus 文档](https://milvus.io/docs)
- [Zilliz Cloud](https://docs.zilliz.com/docs)
- [腾讯混元大模型文档](https://cloud.tencent.com/document/product/1729)

---

*文档版本: v1.3*
*最后更新: 2026-04-27*
