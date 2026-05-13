"""后端配置包（无聚合 re-export，避免兼容层双维护）。

直引示例：

- ``from config.typed_settings import get_settings, reset_settings_cache, get_embedding_output_dimension``
- ``from config.env import load_env_file, ENVIRONMENT``
- ``from config.typed_settings import get_settings``（``admin_api_token``、``cors_allowed_origins`` 等）
- ``from config.validation import validate_config``
- ``from config.prompts import build_rag_system_prompt, build_base_system_prompt``
- ``from config.app import QUICK_ACTIONS, RAG_TOP_K, CHAT_HISTORY_LIMIT``
- ``from config.app import ZSB_DEFAULT_SELF_SERVICE_URL, STRUCTURED_QUERY_PROFILES_PATH``（数据库 URL 见 ``get_settings().database_url``）
- ``from config.retrieval import get_retrieval_config, get_default_retrieval_params``
"""
