"""FastAPI 依赖：应用级单例（``app.state``）与数据库会话。"""

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, Request
from sqlmodel import Session

from services.domain.chat.types import ChatRuntimeDeps
from services.infra.database import get_db_session


def get_chat_runtime_deps(request: Request) -> ChatRuntimeDeps:
    """从 app.state 读取启动时初始化的运行时依赖。"""
    return request.app.state.chat_runtime_deps


def get_knowledge_upload_dir() -> str:
    from config.typed_settings import get_settings

    return get_settings().knowledge_upload_dir


def get_db() -> Generator[Session, None, None]:
    """与 ``get_db_session`` 上下文语义一致（成功提交、异常回滚）。"""
    with get_db_session() as session:
        yield session


ChatRuntimeDepsDep = Annotated[ChatRuntimeDeps, Depends(get_chat_runtime_deps)]
KnowledgeUploadDirDep = Annotated[str, Depends(get_knowledge_upload_dir)]
DbSessionDep = Annotated[Session, Depends(get_db)]
