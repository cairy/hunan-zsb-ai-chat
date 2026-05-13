# 云函数（SCF）资源登记清单

用于上线前记录 Zilliz / Milvus、对话网关等与环境变量映射。文档与二进制存储当前仅 **本地目录**（`STORAGE_PROVIDER=local`）；对象存储 COS 已从代码路径移除。

## 1. 资源信息

| 资源 | 控制台值 | 对应环境变量 | 备注 |
|------|----------|--------------|------|
| Zilliz / Milvus 连接 URI | `____` | `VECTOR_MILVUS_URI` | 控制台「Connect」中的 HTTPS 端点 |
| Zilliz / Milvus Token | `____` | `VECTOR_MILVUS_TOKEN` | API Key 或 token |
| Milvus database | `____` | `VECTOR_DATABASE_NAME` | 常见 `default` |
| 向量集合名 | `____` | `VECTOR_COLLECTION_NAME` | 与索引构建一致 |
| 对话 / TokenHub API Key | `____` | `LLM_API_KEY` | OpenAI 兼容 Chat |

## 2. 凭证与权限

| 项目 | 是否完成 |
|------|----------|
| Zilliz 集群已创建且网络可达 SCF | [ ] |
| 已在部署环境注入 `VECTOR_MILVUS_URI` / `VECTOR_MILVUS_TOKEN` | [ ] |
| `VECTOR_PROVIDER=cloud` 且依赖使用 `requirements-scf.txt`（含 pymilvus） | [ ] |

## 3. 生产配置自检

在部署机器执行：

```bash
cd backend
python -c "from config.validation import validate_config; validate_config(); print('config ok')"
python -c "from services.factory import ProviderFactory; print('providers:', type(ProviderFactory.create_document_store()).__name__, type(ProviderFactory.create_vector_store()).__name__, type(ProviderFactory.create_embedding_provider()).__name__)"
```

## 4. 数据与联调

```bash
cd backend
python scripts/reindex_documents.py --dry-run
python scripts/reindex_documents.py
curl -sS https://your-api-domain/health
```

## 5. 考试科目澄清流程检查项

| 检查项 | 是否完成 |
|------|----------|
| `INTENT_LLM_ENABLED` 与 `INTENT_LLM_*` 已按环境配置（考试科目 pending 复用同组配置） | [ ] |
| 首轮“考试科目泛问”可进入院校澄清，返回候选院校列表 | [ ] |
| 在院校歧义阶段回复明确院校代码（如 `10541`）后，能进入“补专业”阶段 | [ ] |
| 连续模糊回复时会升级为“仅回复候选代码/完整校名”，不出现重复死循环 | [ ] |
| 回复“换问题/不查了”可正确退出 pending，不污染后续话题 | [ ] |
