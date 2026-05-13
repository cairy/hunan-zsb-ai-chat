"""数据库引擎、会话生命周期与表结构管理。

管理全局 SQLModel 引擎单例、``get_db_session`` 上下文、建表/删表，以及对既有 SQLite
库做轻量列/索引补丁。不负责业务仓储逻辑。
"""

import logging
from contextlib import contextmanager
from typing import Generator
import os

from sqlmodel import create_engine, Session as DBSession, SQLModel

from sqlalchemy.engine.url import make_url

from config.typed_settings import get_settings
from models.db_models import DocumentModel, SessionModel, MessageModel, KnowledgeChunkModel
from models.zsb_data_models import (  # noqa: F401 — 注册到 SQLModel.metadata
    ZsbCompetitionExemptionRowModel,
    ZsbDatasetModel,
    ZsbIngestRunModel,
    ZsbSchoolRowModel,
    ZsbExaminationMajorRowModel,
    ZsbScheduleRowModel,
    ZsbZydkRowModel,
    ZsbSchoolAliasModel,
)

logger = logging.getLogger(__name__)

# 全局引擎实例
_engine = None


def _mask_database_url(url_str: str) -> str:
    """脱敏 DSN：保留 backend/host/db，密码替换为 ``***``，便于排障日志而不泄露凭据。"""
    try:
        u = make_url(url_str)
    except Exception:
        return "<invalid-url>"
    if u.password:
        u = u.set(password="***")
    return str(u)


def _ensure_sqlite_parent_dir(url_str: str) -> None:
    """仅为 SQLite 文件库创建父目录；``:memory:`` 与其它方言不创建。"""
    try:
        u = make_url(url_str)
    except Exception:
        return
    if u.get_backend_name() != "sqlite":
        return
    database = (u.database or "").strip()
    if not database or database == ":memory:":
        return
    db_path = database
    if not os.path.isabs(db_path):
        db_path = os.path.abspath(db_path)
    db_dir = os.path.dirname(db_path)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
        logger.info("创建数据目录: %s", db_dir)


def get_engine():
    """获取或创建数据库引擎（单例模式）"""
    global _engine
    if _engine is None:
        settings = get_settings()
        database_url = settings.database_url
        connect_args = (
            {"check_same_thread": settings.database_check_same_thread}
            if database_url.strip().lower().startswith("sqlite")
            else {}
        )
        _ensure_sqlite_parent_dir(database_url)
        _engine = create_engine(
            database_url,
            echo=get_settings().database_echo,  # 独立开关控制 SQL 输出
            connect_args=connect_args,
        )
        logger.info("数据库引擎初始化完成: %s", _mask_database_url(database_url))

    return _engine


@contextmanager
def get_db_session() -> Generator[DBSession, None, None]:
    """
    获取数据库会话上下文管理器
    使用方式:
        with get_db_session() as session:
            repo = SessionRepository(session)
            session_obj = repo.get_by_id(session_id)
    """
    from sqlalchemy import text
    engine = get_engine()
    session = DBSession(engine)
    try:
        # 启用外键约束
        if get_settings().database_url.startswith("sqlite"):
            session.exec(text("PRAGMA foreign_keys=ON"))

        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _apply_sqlite_schema_patches(engine) -> None:
    """
    对已存在的 SQLite 库追加列/索引（create_all 不会 ALTER 旧表）。
    其它方言暂不自动补丁，依赖迁移工具。
    """
    from sqlalchemy import text, inspect

    url = str(engine.url)
    if not url.startswith("sqlite"):
        return
    try:
        insp = inspect(engine)
        tables = insp.get_table_names()
    except Exception as e:
        logger.warning("schema inspect skipped: %s", e)
        return
    if "messages" not in tables:
        return
    cols = {c["name"] for c in insp.get_columns("messages")}
    with engine.begin() as conn:
        if "client_request_id" not in cols:
            conn.execute(
                text("ALTER TABLE messages ADD COLUMN client_request_id VARCHAR(128)")
            )
            logger.info("已追加 messages.client_request_id")
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_messages_session_client "
                "ON messages (session_id, client_request_id) "
                "WHERE client_request_id IS NOT NULL AND length(trim(client_request_id)) > 0"
            )
        )


def create_tables():
    """创建所有表结构"""
    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    _apply_sqlite_schema_patches(engine)
    logger.info("数据库表结构创建完成")


def drop_tables():
    """删除所有表（开发测试用，慎用！）"""
    engine = get_engine()
    SQLModel.metadata.drop_all(engine)
    logger.info("数据库表结构已删除")


def reset_database():
    """重置数据库（删除并重新创建表）"""
    drop_tables()
    create_tables()
    logger.info("数据库已重置")


def get_db_stats() -> dict:
    """获取数据库统计信息（仅暴露计数与方言，不回显完整 DSN）。"""
    with get_db_session() as session:
        from sqlmodel import select, func

        doc_count = session.exec(select(func.count(DocumentModel.id))).one()
        session_count = session.exec(select(func.count(SessionModel.id))).one()
        message_count = session.exec(select(func.count(MessageModel.id))).one()
        chunk_count = session.exec(select(func.count(KnowledgeChunkModel.id))).one()

        try:
            backend = make_url(get_settings().database_url).get_backend_name()
        except Exception:
            backend = "unknown"

        return {
            "documents": doc_count,
            "sessions": session_count,
            "messages": message_count,
            "chunks": chunk_count,
            "backend": backend,
        }


def check_connection() -> bool:
    """检查数据库连接是否正常"""
    try:
        from sqlalchemy import text
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as e:
        logger.error("连接检查失败: %s", e)
        return False


def close_engine():
    """关闭数据库引擎（应用关闭时调用）"""
    global _engine
    if _engine:
        _engine.dispose()
        _engine = None
        logger.info("数据库引擎已关闭")
