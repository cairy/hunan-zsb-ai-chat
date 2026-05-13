"""会话活跃校验：过期会话不可用于聊天。"""

from datetime import datetime, timedelta

from sqlmodel import Session as DBSession, SQLModel, create_engine

from models.db_models import SessionModel
from repositories.session_repo import SessionRepository


def test_get_active_for_chat_rejects_expired():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with DBSession(engine) as s:
        repo = SessionRepository(s)
        m = SessionModel(
            session_id="sess_exp_test",
            status="active",
            expired_at=datetime.utcnow() - timedelta(days=1),
        )
        repo.create(m)
    with DBSession(engine) as s:
        repo = SessionRepository(s)
        assert repo.get_active_for_chat("sess_exp_test") is None
        assert repo.get_by_id("sess_exp_test") is not None
