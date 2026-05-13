"""数据库接入 typed settings 后的 connect_args 行为。"""

import pytest

from config.typed_settings import reset_settings_cache
from services.infra import database as db_module


@pytest.fixture(autouse=True)
def _reset_database_state():
    reset_settings_cache()
    db_module._engine = None
    yield
    reset_settings_cache()
    db_module._engine = None


def test_connect_args_sqlite_includes_check_same_thread(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./data/test_app.db")
    monkeypatch.setenv("DEBUG", "false")
    captured = {}

    def _fake_create_engine(url, echo, connect_args):
        captured["url"] = url
        captured["echo"] = echo
        captured["connect_args"] = connect_args
        return object()

    monkeypatch.setattr(db_module, "create_engine", _fake_create_engine)

    db_module.get_engine()
    assert captured["url"] == "sqlite:///./data/test_app.db"
    assert captured["connect_args"] == {"check_same_thread": False}


def test_connect_args_postgres_empty(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg2://u:p@127.0.0.1:5432/app")
    monkeypatch.setenv("DEBUG", "false")
    captured = {}

    def _fake_create_engine(url, echo, connect_args):
        captured["url"] = url
        captured["connect_args"] = connect_args
        return object()

    monkeypatch.setattr(db_module, "create_engine", _fake_create_engine)

    db_module.get_engine()
    assert captured["url"] == "postgresql+psycopg2://u:p@127.0.0.1:5432/app"
    assert captured["connect_args"] == {}
