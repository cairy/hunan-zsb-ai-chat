# backend/scripts 说明

本目录包含与知识库相关的**运维脚本**，其中 **`fetch_*.py` 系列**从湖南省教育考试院专升本公开接口拉取数据并生成 Markdown，便于后续**定时任务或 CI 自动化更新**后再走知识库入库流程。

---

## 一、数据拉取脚本（`fetch_*_markdown.py`）

以下脚本依赖 **Python 3**，仅用标准库 `urllib`、`json`、`ssl` 等，**无需额外 pip 包**。建议在项目根目录激活虚拟环境后执行。

| 脚本 | 数据源（GET） | 默认输出文件 | 说明 |
|------|----------------|-------------|------|
| [`fetch_zydk_markdown.py`](fetch_zydk_markdown.py) | `https://zsb.hneao.cn/api/zydk/list` | `zydk_zhuanye_guide.md` | 专科与本科专业对应关系（分页拉取，数据量大） |
| [`fetch_key_schedule_markdown.py`](fetch_key_schedule_markdown.py) | `https://zsb.hneao.cn/api/commonProblem/getKeySchedule` | `zsb_key_schedule.md` | 关键日程（报名、填志愿、成绩查询等阶段） |
| [`fetch_enrollment_schools_markdown.py`](fetch_enrollment_schools_markdown.py) | `https://zsb.hneao.cn/api/business/getEnrollmentSchools` | `zsb_enrollment_schools.md` | 招生院校及官网、招生简章/大纲链接 |
| [`fetch_examination_subjects_markdown.py`](fetch_examination_subjects_markdown.py) | `https://zsb.hneao.cn/api/business/getExaminationSubjectsList` | `zsb_examination_subjects.md` | 各招生本科专业考试科目（含 `data.year`） |

### 通用参数

- `-o` / `--output`：输出 Markdown 路径（建议使用 `data/` 下固定文件名，便于自动化覆盖）。
- `--no-verify-ssl`：跳过 HTTPS 证书校验。若本机 Python 证书链异常导致拉取失败时使用；**生产环境建议修复证书后再去掉该选项。**

### 执行示例（在 `backend` 目录下）

```bash
cd backend
source ../.venv/bin/activate   # Windows 使用 .venv\Scripts\activate

python scripts/fetch_zydk_markdown.py -o ../data/zydk_zhuanye_guide.md
python scripts/fetch_key_schedule_markdown.py -o ../data/zsb_key_schedule.md
python scripts/fetch_enrollment_schools_markdown.py -o ../data/zsb_enrollment_schools.md
python scripts/fetch_examination_subjects_markdown.py -o ../data/zsb_examination_subjects.md
```

证书报错时可按需为单条命令追加 `--no-verify-ssl`。

### 与知识库的关系

1. 脚本**只生成 `.md` 文件**，不会自动写入向量库。
2. 更新 RAG 内容需要：将生成文件**上传**至后端知识库（例如管理端 `POST /knowledge/upload`），或通过现有「文档路径索引」流程重新处理对应文件。
3. 对于与结构化表完全重复的纯名单文件（如「实施方案附件1 招生高校名单」），约定**不上传**到知识库；此类问答由聊天侧直接查 `zsb_*` 数据表返回。
4. 接口数据会随招考年度调整；**建议在每年政策更新后**重新拉取并重新索引相关文档。

**结构化表（聊天侧查表）**：[`ingest_zsb_data.py`](ingest_zsb_data.py) 将**同一批**公开接口数据写入**当前** `DATABASE_URL` 的 `zsb_*` 表，供「考试科目」等对话路由**不经向量检索**直接查库。在 `backend` 下执行 `python scripts/ingest_zsb_data.py --all`（可选 `--no-verify-ssl`）。不替代 `fetch_*.md` 与 RAG 索引。旧脚本名 `ingest_zsb_to_sqlite.py` 已弃用，避免误以为仅支持 SQLite。配置 `ADMIN_API_TOKEN` 时，亦可在服务上打开 **`/admin/zsb`** 做元数据维护与入队同步（`POST /admin/zsb/sync`），与命令行二选一或配合使用。

---

## 二、索引与评测脚本

| 脚本 | 作用 |
|------|------|
| [`reindex_documents.py`](reindex_documents.py) | 对数据库中**已有文档记录**逐个删除向量并重新 `process_document`，支持 `--dry-run/--limit/--offset/--document-id`，用于云端切换后全量重建。 |
| [`eval_retrieval.py`](eval_retrieval.py) | 对固定查询做 RAG 检索冒烟/基线评测，用于变更后快速对比效果。 |

二者需在 **`backend` 为当前工作目录** 且能加载项目配置与数据库/向量库时运行（见各文件顶部 `sys.path` 处理）。

---

## 三、自动化更新集成建议

可将以下流程接到 **Cron、GitHub Actions、自建任务队列** 等：

1. **拉取**：按顺序或并行执行四个 `fetch_*.py`，`-o` 指向仓库内统一目录（如 `data/`）。
2. **校验**（可选）：检查退出码、或对生成文件做最小行数/关键字探测。
3. **入库**：调用项目 API 上传新 Markdown，或在服务器上用与线上一致的「本地路径 + 建文档记录 + 索引」流程。
4. **避免重复**：若同一 `document_id` 对应文件被覆盖，使用管理端「重新索引」或先删后传，以项目实际接口为准。

**频率**：日程与院校列表更新频率可能较高；`zydk` 全量较大，可适当降低频率（如仅在年度目录变更后执行）。以考试院官网与接口稳定性为准。

**合规**：数据来源于教育考试院公示接口，自动化拉取时请遵守其服务条款与爬取频率，避免短时高并发请求。

---

## 四、人工维护文档（非脚本生成）

以下文件位于 `data/`，通常**不通过上述接口生成**，需随政策手改或单独流程维护：

- `湖南省专升本信息网与报名说明.md` — 平台入口与操作说明（RAG 补充）。
- `湖南省2026年普通高等学校专升本考试招生工作实施方案.md` — 政策摘录类正文。

自动化流水线中可在拉取脚本之后，根据需要再触发这类文件的重新上传/索引。
