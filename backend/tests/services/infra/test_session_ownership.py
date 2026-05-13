"""会话所有权校验：跨用户读历史/写消息按"会话失效"处理，绝不暴露归属差异。"""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from sqlmodel import Session as DBSession, SQLModel, create_engine

import services.infra.database as _db
from models.db_models import MessageModel, SessionModel
from repositories.message_repo import MessageRepository
from repositories.session_repo import SessionRepository
from services.domain.chat.turn.session_setup import resolve_write_session
from services.infra.session.api import get_chat_messages


@pytest.fixture()
def patched_db(monkeypatch):
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    SQLModel.metadata.create_all(engine)

    @contextmanager
    def fake_session():
        s = DBSession(engine)
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    monkeypatch.setattr(_db, "get_db_session", fake_session)
    return engine


def _seed_session_with_message(engine, *, sid: str, owner: str, content: str) -> None:
    with DBSession(engine) as s:
        srepo = SessionRepository(s)
        mrepo = MessageRepository(s)
        srepo.create(SessionModel(session_id=sid, user_id=owner, status="active"))
        mrepo.create(
            MessageModel(
                message_id=f"msg_{sid}",
                session_id=sid,
                role="user",
                content=content,
                status="completed",
            )
        )


def test_get_chat_messages_returns_replaced_when_owner_mismatch(patched_db):
    _seed_session_with_message(
        patched_db, sid="sess_owner_a", owner="user_a", content="A 的私密提问"
    )

    res = get_chat_messages(session_id="sess_owner_a", user_id="user_b")

    assert res["session_replaced"] is True
    assert res["session_id"] != "sess_owner_a"
    assert res["messages"] == []
    assert res["total"] == 0


def test_get_chat_messages_returns_history_for_owner(patched_db):
    _seed_session_with_message(
        patched_db, sid="sess_owner_ok", owner="user_a", content="A 的私密提问"
    )

    res = get_chat_messages(session_id="sess_owner_ok", user_id="user_a")

    assert res["session_id"] == "sess_owner_ok"
    assert "session_replaced" not in res
    assert len(res["messages"]) == 1
    assert res["messages"][0]["content"] == "A 的私密提问"


def test_get_chat_messages_anonymous_keeps_legacy_behavior(patched_db):
    """未传 user_id（旧客户端）保持原行为，否则会破坏在用集成。"""
    _seed_session_with_message(
        patched_db, sid="sess_legacy", owner="user_a", content="hi"
    )
    res = get_chat_messages(session_id="sess_legacy", user_id="")
    assert res["session_id"] == "sess_legacy"
    assert len(res["messages"]) == 1


def test_resolve_write_session_rotates_on_owner_mismatch(patched_db):
    with DBSession(patched_db) as s:
        srepo = SessionRepository(s)
        srepo.create(
            SessionModel(session_id="sess_chat_a", user_id="user_a", status="active")
        )

    with DBSession(patched_db) as s:
        srepo = SessionRepository(s)
        sess, eff_id, replaced = resolve_write_session(
            "sess_chat_a", "user_b", srepo
        )
        assert replaced is True
        assert eff_id != "sess_chat_a"
        assert sess.user_id == "user_b"


def test_resolve_write_session_keeps_session_for_owner(patched_db):
    with DBSession(patched_db) as s:
        srepo = SessionRepository(s)
        srepo.create(
            SessionModel(session_id="sess_chat_ok", user_id="user_a", status="active")
        )

    with DBSession(patched_db) as s:
        srepo = SessionRepository(s)
        sess, eff_id, replaced = resolve_write_session(
            "sess_chat_ok", "user_a", srepo
        )
        assert replaced is False
        assert eff_id == "sess_chat_ok"
        assert sess.session_id == "sess_chat_ok"
