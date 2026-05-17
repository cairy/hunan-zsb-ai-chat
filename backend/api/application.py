"""组装 FastAPI 应用（路由、中间件、生命周期）。``main`` 模块仅负责环境与日志后 ``create_app()``。"""

from __future__ import annotations

import logging
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from api.exceptions import register_exception_handlers
from api.middleware.http_limits import HttpSecurityMiddleware
from api.routes.admin_zsb import create_admin_pages_router, zsb_admin_router
from api.routes.chat import router as chat_router
from api.routes.health import router as health_router
from api.routes.knowledge import knowledge_admin_router, knowledge_public_router
from config.validation import validate_config
from config.typed_settings import get_settings
from logging_config import new_request_id, request_id_var
from services.infra.database import check_connection, close_engine, create_tables
from services.knowledge.documents_admin import DocumentManagementService
from services.infra.factory import (
    ProviderFactory,
    set_default_factory,
)

logger = logging.getLogger("main")


def _build_chat_runtime_deps(*, retrieval_service, indexing_pipeline):
    """启动时构造聊天运行时依赖（由原路由层初始化逻辑迁入，行为不变）。"""
    from config.typed_settings import get_settings
    from services.core.llm.service import LLMService
    from services.domain.chat.types import ChatRuntimeDeps
    from services.knowledge.service import KnowledgeService

    logger.info("使用 SQLite 数据库持久化（会话与消息经 get_db_session）")

    llm_service = None
    use_mock_fallback = False
    response_cache: OrderedDict[str, Any] = OrderedDict()

    try:
        s = get_settings()
        if not s.llm_api_key.strip():
            logger.warning("API Key 未配置，将使用 Mock 降级模式")
            use_mock_fallback = True
        else:
            logger.info("使用 API: %s", s.llm_base_url)
            llm_service = LLMService(
                api_key=s.llm_api_key,
                timeout=s.llm_timeout_seconds,
            )
            logger.info("LLM 服务初始化成功")
    except Exception as e:
        logger.error("LLM 服务初始化失败: %s", e)
        use_mock_fallback = True

    knowledge_service = None
    use_rag = False
    try:
        knowledge_service = KnowledgeService(
            retrieval_service=retrieval_service,
            indexing_pipeline=indexing_pipeline,
        )
        use_rag = True
        logger.info("知识服务初始化成功，RAG 已启用")
    except Exception as e:
        logger.warning("知识服务初始化失败: %s", e)
        logger.info("RAG 功能将被禁用，使用基础问答模式")
        knowledge_service = None
        use_rag = False

    return ChatRuntimeDeps(
        llm_service=llm_service,
        knowledge_service=knowledge_service,
        use_rag=use_rag,
        use_mock_fallback=use_mock_fallback,
        response_cache=response_cache,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Chat Service API starting")
    validate_config()
    try:
        get_settings()
        logger.info("typed settings 预检通过")
    except Exception as exc:
        logger.exception("typed settings 预检失败，终止启动: %s", exc)
        raise

    try:
        create_tables()
        if check_connection():
            logger.info("数据库连接正常")
        else:
            logger.warning("数据库连接异常（仍以 degraded 模式继续）")
    except Exception as e:
        logger.exception("数据库初始化失败: %s", e)

    factory = ProviderFactory()
    set_default_factory(factory)

    # 显式创建基础设施依赖，消除 RetrievalService / IndexingPipeline 的懒加载
    try:
        vector_store = factory.create_vector_store()
        await vector_store.ensure_ready()
        embedding_provider = factory.create_embedding_provider()
        document_store = factory.create_document_store()
        logger.info("基础设施依赖创建完成")
    except Exception as e:
        logger.exception("基础设施初始化失败: %s", e)
        raise

    from services.core.rag.retrieval import RetrievalService, set_retrieval_service
    from services.core.rag.indexing import IndexingPipeline

    retrieval_service = RetrievalService(
        vector_store=vector_store,
        embedding_provider=embedding_provider,
    )
    set_retrieval_service(retrieval_service)
    logger.info("RetrievalService 初始化完成")

    indexing_pipeline = IndexingPipeline(
        document_store=document_store,
        vector_store=vector_store,
        embedding_provider=embedding_provider,
    )

    app.state.chat_runtime_deps = _build_chat_runtime_deps(
        retrieval_service=retrieval_service,
        indexing_pipeline=indexing_pipeline,
    )

    deps = app.state.chat_runtime_deps
    app.state.document_management_service = DocumentManagementService(
        knowledge_service=deps.knowledge_service,
    )

    yield

    logger.info("Chat Service API shutting down")
    try:
        await factory.close_all()
    except Exception as e:
        logger.warning("关闭 Provider 工厂失败: %s", e)
    set_default_factory(None)
    close_engine()


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        incoming = request.headers.get("x-request-id") or request.headers.get(
            "X-Request-ID"
        )
        rid = incoming or new_request_id()
        token = request_id_var.set(rid)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = rid
            return response
        finally:
            request_id_var.reset(token)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Chat Service API",
        description="专升本政策咨询 AI 服务",
        version="1.0.0",
        lifespan=lifespan,
    )
    # document_management_service 在 lifespan 中初始化，
    # 因为创建它需要 KnowledgeService，而 KnowledgeService 又依赖 RetrievalService 单例。

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(HttpSecurityMiddleware)
    app.add_middleware(RequestIdMiddleware)

    register_exception_handlers(app)

    app.include_router(health_router)
    app.include_router(chat_router)
    app.include_router(knowledge_public_router)
    app.include_router(knowledge_admin_router)
    app.include_router(zsb_admin_router)

    backend_root = Path(__file__).resolve().parent.parent
    admin_static_dir = backend_root / "static" / "admin"
    app.include_router(create_admin_pages_router(admin_static_dir))

    if admin_static_dir.exists():
        app.mount(
            "/admin/static",
            StaticFiles(directory=str(admin_static_dir)),
            name="admin-static",
        )

    return app
