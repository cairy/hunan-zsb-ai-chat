# 湖南专升本政策 AI 问答助手

> 面向湖南省统招专升本考生的政策咨询微信小程序，基于 RAG（检索增强生成）与腾讯混元大模型，提供秒级、可溯源的政策解答。

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11-3776AB.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-async-009688.svg)](https://fastapi.tiangolo.com/)

---

## ✨ 特性

- 🎯 **政策精准问答**：基于官方政策文档的 RAG 检索，回答附带来源出处
- 🔀 **意图级联识别**：固定句式 → 范例向量 → JSON 意图模型三级流水线，降低 LLM 调用成本
- 📊 **结构化查询**：招生院校、考试科目、关键日程等走 SQL 查表，准确率高于纯 RAG
- 🌊 **流式响应**：SSE 输出，首字延迟低
- 🔌 **双模式部署**：本地（Chroma + BGE）/ 云端（Milvus·Zilliz + DashScope）一键切换
- 🛡️ **生产就绪**：限流、错误码、健康检查、结构化日志、配置校验全套

---

## 🏗️ 技术栈

| 分层 | 选型 |
|------|------|
| **前端** | 微信小程序（Skyline 渲染） |
| **后端** | FastAPI + Uvicorn + Python 3.11 |
| **LLM** | 腾讯混元（OpenAI 兼容，via TokenHub） |
| **向量库** | Chroma（本地）/ Milvus·Zilliz（云端） |
| **Embedding** | BGE-large-zh（本地）/ DashScope 百炼（云端） |
| **关系库** | SQLModel + SQLite（开发）/ MySQL·PostgreSQL（生产） |
| **混合检索** | 稠密向量 + BM25 RRF 融合 |
| **部署** | 腾讯云 SCF Web 函数 / TKE 容器 / 自建服务器 |

---

## 📦 项目结构

```
.
├── miniProgram/              # 微信小程序前端
│   ├── pages/                # 页面（chat、history 等）
│   ├── components/           # 组件（chat-message、chat-input 等）
│   └── utils/                # 工具与环境配置（env.js / api.js）
├── backend/                  # FastAPI 后端
│   ├── api/                  # 路由与依赖注入
│   ├── services/
│   │   ├── core/             # 检索、嵌入、文本处理等通用能力
│   │   ├── domain/           # 业务领域（chat、intent、zsb、structured）
│   │   ├── infra/            # 基础设施（向量库、关系库、存储）
│   │   └── knowledge/        # 知识库门面
│   ├── models/               # SQLModel ORM 数据模型
│   ├── repositories/         # 数据访问层
│   ├── handlers/             # HTTP 边界（流式 / 错误处理）
│   ├── config/               # 配置（typed_settings + validation）
│   ├── scripts/              # 数据抓取、索引、迁移脚本
│   ├── static/admin/         # 知识库管理后台（HTML/JS）
│   ├── tests/                # Pytest 测试
│   ├── docs/                 # 后端架构与部署文档
│   └── settings/             # 范例语料、查表 profile 等运行期配置
├── ARCHITECTURE.md           # 完整架构设计
├── CHANGELOG.md              # 版本变更记录
└── ROADMAP.md                # 开发路线图
```

---

## 🚀 快速开始

### 前置依赖

- Python 3.11+
- Node.js（仅前端开发者工具需要）
- [微信开发者工具](https://developers.weixin.qq.com/miniprogram/dev/devtools/download.html)

### 后端启动（本地模式）

```bash
# 1. 克隆仓库
git clone <your-repo-url> zsb-mini
cd zsb-mini

# 2. 创建虚拟环境
python -m venv .venv && source .venv/bin/activate

# 3. 安装依赖（本地全量）
pip install -r backend/requirements-local.txt

# 4. 配置环境变量
cp backend/.env.example backend/.env
# 编辑 backend/.env，至少填入 LLM_API_KEY（无 Key 时聊天走 Mock 降级）

# 5. 启动服务（约定 cwd = 仓库根，便于 ./data/ 路径生效）
uvicorn main:app --reload --port 9000 --app-dir backend
```

后端就绪后访问 [http://127.0.0.1:9000/docs](http://127.0.0.1:9000/docs) 查看 OpenAPI 文档；管理后台位于 `/admin/knowledge` 与 `/admin/zsb`（需 `ADMIN_API_TOKEN`）。

### 小程序启动

1. 用微信开发者工具导入 `miniProgram/` 目录
2. 修改 `miniProgram/utils/env.js`：将 `develop` 指向本地后端（默认已是 `http://127.0.0.1:9000`），`trial`/`release` 填入你部署的生产 HTTPS 域名
3. 在 `miniProgram/project.config.json` 替换为自己的 `appid`
4. 编译运行

### 知识库导入

```bash
cd backend

# 抓取并入库湖南省专升本招生院校 / 考试科目 / 关键日程
python scripts/fetch_enrollment_schools_markdown.py
python scripts/ingest_zsb_data.py --all

# 政策文档通过管理后台 /admin/knowledge 上传，或脚本批量导入
```

---

## ⚙️ 配置说明

完整配置见 [`backend/.env.example`](backend/.env.example)，关键项：

| 变量 | 说明 |
|------|------|
| `LLM_API_KEY` | 大模型 API Key（TokenHub / OpenAI 兼容网关） |
| `LLM_BASE_URL` | 大模型基址（如腾讯 TokenHub） |
| `DATABASE_URL` | 关系库连接串（生产必须 MySQL/PostgreSQL） |
| `VECTOR_PROVIDER` | `local`（Chroma）/ `cloud`（Milvus·Zilliz） |
| `EMBEDDING_PROVIDER` | `local`（BGE）/ `dashscope`（百炼） |
| `ADMIN_API_TOKEN` | 知识库管理接口 Bearer Token（生产必填） |

`ENVIRONMENT=production` 时缺 `LLM_API_KEY` / `ADMIN_API_TOKEN` 将阻止启动。

---

## ☁️ 生产部署

支持三种部署形态，详见 [`backend/docs/tencent-cloud-deployment.md`](backend/docs/tencent-cloud-deployment.md)：

- **腾讯云 SCF Web 函数**（Uvicorn + `scf_bootstrap`，适合波动调用）
- **TKE 容器**（高可用，便于横向扩容）
- **轻量应用服务器**（成本可控，自建 Nginx 反代）

生产环境建议：
- `VECTOR_PROVIDER=cloud` + Zilliz Cloud
- `EMBEDDING_PROVIDER=dashscope`（百炼 `text-embedding-v4`）
- `DATABASE_URL` 指向外置 MySQL/PostgreSQL
- `ADMIN_API_TOKEN` 与 `LLM_API_KEY` 经环境变量注入（勿写入代码包）

---

## 📚 文档导航

| 文档 | 内容 |
|------|------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | 整体架构、模块边界、链路图 |
| [ROADMAP.md](ROADMAP.md) | 开发路线图与里程碑 |
| [CHANGELOG.md](CHANGELOG.md) | 版本变更记录 |
| [backend/README.md](backend/README.md) | 后端入门与推荐阅读顺序 |
| [backend/docs/intent-system.md](backend/docs/intent-system.md) | 意图识别三级流水线 |
| [backend/docs/rag-system.md](backend/docs/rag-system.md) | RAG 检索与混合检索 |
| [backend/docs/knowledge-pipeline.md](backend/docs/knowledge-pipeline.md) | 知识库管线（解析→切分→向量化） |
| [backend/docs/tencent-cloud-deployment.md](backend/docs/tencent-cloud-deployment.md) | 腾讯云部署指南 |
| [backend/docs/performance-tuning.md](backend/docs/performance-tuning.md) | 性能调优 |

---

## 🧪 测试与代码风格

```bash
cd backend
pytest                     # 全量测试（asyncio 自动模式已在 pytest.ini 启用）
ruff check . && ruff format . --diff   # Lint 与格式化
```

代码规范见 [AGENTS.md](AGENTS.md)（模块划分、命名、重构原则等）。

---

## 🔗 相关资源

- [微信小程序开发文档](https://developers.weixin.qq.com/miniprogram/dev/)
- [腾讯混元大模型 TokenHub](https://console.cloud.tencent.com/tokenhub)
- [阿里云百炼 DashScope](https://www.aliyun.com/product/bailian)
- [Zilliz Cloud（向量库）](https://zilliz.com.cn)

---

## 📄 License

[MIT](LICENSE) © 2026 cairy
