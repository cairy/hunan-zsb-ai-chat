"""
云函数配置管理

================================================================================
环境变量命名规范（唯一键名；不设旧名回退）
================================================================================

前缀职责
--------
- ``LLM_*``：OpenAI 兼容对话（Chat Completions）的密钥、网关与生成参数。
- ``INTENT_ROUTING_*`` / ``INTENT_RETRIEVAL_*`` / ``INTENT_LLM_*``：结构化意图级联（YAML 句式、内存范例检索、JSON 意图小模型）；与知识库 ``VECTOR_*`` 隔离，嵌入复用 ``EMBEDDING_*``。
- ``VECTOR_*``：向量库连接与逻辑资源名；与 ``VECTOR_PROVIDER`` 联用。
- ``EMBEDDING_*``：**凡文本嵌入相关**（本地模型、远程 API、Ollama 等）均用此前缀；
  禁止再使用 ``LOCAL_EMBEDDING_*``、``OLLAMA_*``、``TENCENT_EMBEDDING_*`` 等旧名。
- ``STORAGE_PROVIDER`` / ``LOCAL_STORAGE_PATH``：文档二进制存储（当前仅 ``local``；``minio`` 未实现）。
- ``DATABASE_*``：应用关系库（SQLModel）；与向量库无关。

``VECTOR_PROVIDER`` 与 ``VECTOR_*``
------------------------------------
- ``local``：本机 Chroma；``VECTOR_CHROMA_PERSIST_DIR``、``VECTOR_COLLECTION_NAME``。
- ``cloud``：远程 Milvus / Zilliz（``pymilvus``）；``VECTOR_MILVUS_URI``、``VECTOR_MILVUS_TOKEN``、
  ``VECTOR_DATABASE_NAME``、``VECTOR_COLLECTION_NAME``。

``EMBEDDING_PROVIDER`` 与 ``EMBEDDING_*``（**仓库内完整约定见** 项目根 ``.cursor/rules/workspace-conventions.mdc``，嵌入「核心表」以 **``EMBEDDING_MODEL``** / 密钥 / Base / 维度的统一键名为准，勿再叠 ``EMBEDDING_DASHSCOPE_*`` 等同义项）
------------------------------------------
- ``local``：``EMBEDDING_MODEL``、``EMBEDDING_OFFLINE``（HuggingFace 仅离线等）。
- ``ollama``：预留 Provider（当前未实现）。
- ``openai``：预留；接入时在此块补充键名。
- ``dashscope``：百炼 OpenAI 兼容嵌入；**核心键** 使用 ``EMBEDDING_MODEL`` / ``EMBEDDING_API_KEY`` / ``EMBEDDING_BASE_URL`` / ``EMBEDDING_DIMENSIONS`` 等，与规则文件及 ``validate_config`` 一致。

新增 Provider 或新的可调参数时，应优先使用上表与 ``.cursor/rules/workspace-conventions.mdc`` 已有前缀，并同步本块、``config`` 实现与 ``.env.example``。
"""

import os


def load_env_file():
    """加载 ``backend/.env``（与 ``cp backend/.env.example backend/.env`` 约定一致）；不覆盖已存在的环境变量。"""
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
    env_file = os.path.join(backend_dir, '.env')
    if os.path.exists(env_file):
        with open(env_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    if key not in os.environ:
                        os.environ[key] = value

# 本地开发时自动加载
if os.environ.get('ENVIRONMENT') != 'production':
    load_env_file()

# 运行环境：development / production
ENVIRONMENT = os.environ.get('ENVIRONMENT', 'development')
