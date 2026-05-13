"""
服务层根包。

**子系统（依赖大致自上而下）**
- ``infra/``：数据库、鉴权、Provider 工厂等
- ``core/``：嵌入、LLM、RAG、文档解析等算法与模型侧能力
- ``knowledge/``：面向业务的检索与知识服务
- ``domain/``：意图、结构化查表、聊天编排
- ``domain/zsb/``：省平台数据 ingest、管理端与结构化查表 YAML（``query_profiles``）等

以下导出沿用已久的便捷符号（LLM）；其余请从具体子模块导入。
"""

from services.core.llm.service import LLMService, get_llm_service, init_llm_service

__all__ = [
    "LLMService",
    "init_llm_service",
    "get_llm_service",
]
