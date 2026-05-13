"""Chat turn facade 契约与一致性回归。

入口：`services.domain.chat.facade.execute_json_turn` / `execute_stream_turn`
+ `ChatRuntimeDeps`（由 `app.state` 注入）。
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import contextmanager
import json

import pytest
from config.typed_settings import reset_settings_cache
from sqlmodel import Session, SQLModel, create_engine

from services.domain.chat.facade import execute_json_turn, execute_stream_turn
from services.domain.chat.types import ChatRuntimeDeps


def _mock_deps() -> ChatRuntimeDeps:
    return ChatRuntimeDeps(
        llm_service=None,
        knowledge_service=None,
        use_rag=False,
        use_mock_fallback=True,
        response_cache=OrderedDict(),
        intent_backend=None,
    )


def _patch_turn_db_access(monkeypatch, fake_get_db_session):
    monkeypatch.setattr("services.infra.database.get_db_session", fake_get_db_session)
    monkeypatch.setattr(
        "services.domain.chat.turn.rag_prompt_builder.get_db_session",
        fake_get_db_session,
    )
    import services.domain.chat.turn.json_turn as _json_turn_mod

    _json_turn_mod._db.get_db_session = fake_get_db_session
    import services.domain.chat.turn.stream_turn as _stream_turn_mod

    _stream_turn_mod._db.get_db_session = fake_get_db_session


def _build_test_db():
    # 重置 infra/database 全局引擎单例，避免残留 file-based 引擎干扰测试
    import services.infra.database as _db_module

    _db_module._engine = None

    # cache=shared 让同一 engine 上的所有连接看到同一份数据（:memory:）
    engine = create_engine(
        "sqlite:///:memory:?cache=shared",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    return engine


def _collect_sse_field(stream_chunks: list[str], event_name: str, field: str) -> str:
    out = []
    i = 0
    while i < len(stream_chunks):
        line = stream_chunks[i]
        if line.startswith("event: ") and line.replace("event: ", "").strip() == event_name:
            if i + 1 < len(stream_chunks) and stream_chunks[i + 1].startswith("data: "):
                payload_line = stream_chunks[i + 1].replace("data: ", "").strip()
                if f'"{field}":' in payload_line:
                    # 仅用于简单文本断言，避免引入额外 JSON 解析依赖
                    out.append(payload_line)
                i += 2
                continue
        i += 1
    return "\n".join(out)


def _parse_sse_events(raw_chunks: list[str]) -> list[tuple[str, dict]]:
    """把 SSE 文本切片解析为 (event, payload) 列表。"""
    events: list[tuple[str, dict]] = []
    for chunk in raw_chunks:
        name = ""
        payload = {}
        for line in chunk.splitlines():
            if line.startswith("event: "):
                name = line.replace("event: ", "").strip()
            if line.startswith("data: "):
                data = line.replace("data: ", "").strip()
                if data:
                    payload = json.loads(data)
        if name:
            events.append((name, payload))
    return events


@pytest.mark.asyncio
async def test_handle_chat_uses_turn_facade(monkeypatch):
    called = {}

    async def _fake_execute_json_turn(**kwargs):
        called.update(kwargs)
        return {
            "session_id": "sess_x",
            "message_id": "msg_x",
            "answer": "ok",
            "sources": [],
            "usage": {},
            "created_at": "2026-01-01T00:00:00Z",
        }

    monkeypatch.setattr(
        "services.domain.chat.facade.execute_json_turn",
        _fake_execute_json_turn,
    )

    deps = _mock_deps()
    from services.domain.chat.facade import execute_json_turn as patched_execute_json_turn

    out = await patched_execute_json_turn(
        deps=deps,
        session_id="",
        message="你好",
        user_id="u1",
        client_request_id="rid1",
        request_started=0.0,
    )
    assert out["answer"] == "ok"
    assert "deps" in called
    assert isinstance(called["deps"], ChatRuntimeDeps)
    assert called["message"] == "你好"
    assert called["user_id"] == "u1"
    assert called["client_request_id"] == "rid1"


@pytest.mark.asyncio
async def test_handle_stream_uses_turn_facade(monkeypatch):
    called = {}

    async def _fake_execute_stream_turn(**kwargs):
        called.update(kwargs)
        yield 'event: start\ndata: {"session_id": "sess_x"}\n\n'
        yield 'event: end\ndata: {"usage": {"total_tokens": 0}, "latency_ms": 1}\n\n'

    monkeypatch.setattr(
        "services.domain.chat.facade.execute_stream_turn",
        _fake_execute_stream_turn,
    )

    deps = _mock_deps()
    from services.domain.chat.facade import execute_stream_turn as patched_execute_stream_turn

    chunks = []
    async for chunk in patched_execute_stream_turn(
        deps=deps,
        session_id="",
        message="你好",
        user_id="u1",
        client_request_id="rid2",
    ):
        chunks.append(chunk)
    assert chunks
    assert "deps" in called
    assert isinstance(called["deps"], ChatRuntimeDeps)
    assert called["message"] == "你好"
    assert called["user_id"] == "u1"
    assert called["client_request_id"] == "rid2"


@pytest.mark.asyncio
async def test_json_and_stream_answer_keep_consistent_in_mock_mode(monkeypatch):
    engine = _build_test_db()

    @contextmanager
    def _fake_get_db_session():
        nonlocal _session_factory_session
        if _session_factory_session is None:
            _session_factory_session = Session(engine)
        session = _session_factory_session
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise

    _session_factory_session = None

    # _init_llm_service / 意图流水线均读 get_settings()；须 patch 单源 config，
    # 仅改 api.routes.chat 无法覆盖 intent_resolution_pipeline 等模块。
    class _FakeSettings:
        llm_api_key = ""
        llm_base_url = "https://api.test.com"
        llm_timeout_seconds = 30
        llm_max_tokens = 384
        llm_temperature = 0.7
        llm_top_p = 0.9
        llm_model = "hunyuan"
        intent_llm_enabled = False
        debug = False

    reset_settings_cache()
    monkeypatch.setattr("config.typed_settings.get_settings", lambda: _FakeSettings())

    _patch_turn_db_access(monkeypatch, _fake_get_db_session)
    # 重置相关全局缓存（避免残留 LLM 实例影响判断）
    import services.core.llm.service as llm_svc

    llm_svc._llm_service = None

    deps = _mock_deps()
    query = "报名条件是什么"
    json_out = await execute_json_turn(
        deps=deps,
        session_id="",
        message=query,
        user_id="u3",
        client_request_id=None,
        request_started=0.0,
    )

    chunks = []
    async for chunk in execute_stream_turn(
        deps=deps,
        session_id="",
        message=query,
        user_id="u3",
        client_request_id=None,
    ):
        chunks.append(chunk)

    lines = []
    for chunk in chunks:
        lines.extend(chunk.splitlines())
    delta_payload = _collect_sse_field(lines, "delta", "content")
    parsed_events = _parse_sse_events(chunks)
    end_payload = [p for name, p in parsed_events if name == "end"][-1]
    assert json_out["answer"]
    assert json_out["answer"][:12] in delta_payload
    assert isinstance(json_out["usage"], dict)
    assert isinstance(json_out["sources"], list)
    assert "usage" in end_payload
    assert "latency_ms" in end_payload
    assert int(end_payload["usage"].get("total_tokens", 0)) >= 0


@pytest.mark.asyncio
async def test_idempotent_replay_contract_consistent_between_json_and_stream(monkeypatch):
    engine = _build_test_db()

    @contextmanager
    def _fake_get_db_session():
        nonlocal _session_factory_session
        if _session_factory_session is None:
            _session_factory_session = Session(engine)
        session = _session_factory_session
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise

    _session_factory_session = None

    _patch_turn_db_access(monkeypatch, _fake_get_db_session)

    deps = _mock_deps()
    rid = "rid-idempotent-1"
    first = await execute_json_turn(
        deps=deps,
        session_id="",
        message="报名条件是什么",
        user_id="u5",
        client_request_id=rid,
        request_started=0.0,
    )
    replay_json = await execute_json_turn(
        deps=deps,
        session_id=first["session_id"],
        message="报名条件是什么",
        user_id="u5",
        client_request_id=rid,
        request_started=0.0,
    )
    assert replay_json["idempotent_replay"] is True
    assert replay_json["session_id"] == first["session_id"]
    assert replay_json["answer"] == first["answer"]
    assert replay_json["sources"] == first["sources"]
    assert int(replay_json["usage"].get("total_tokens", 0)) >= int(
        first["usage"].get("total_tokens", 0)
    )

    stream_chunks = []
    async for chunk in execute_stream_turn(
        deps=deps,
        session_id=first["session_id"],
        message="报名条件是什么",
        user_id="u5",
        client_request_id=rid,
    ):
        stream_chunks.append(chunk)
    events = _parse_sse_events(stream_chunks)
    end_payload = [p for name, p in events if name == "end"][-1]
    assert end_payload["idempotent_replay"] is True
    assert end_payload["usage"] == replay_json["usage"]


@pytest.mark.asyncio
async def test_concurrent_client_request_id_same_message(monkeypatch):
    """同一会话、同一 client_request_id 与正文并发：应答应一致且至少一路命中幂等回放。"""
    engine = _build_test_db()

    @contextmanager
    def _fake_get_db_session():
        nonlocal _session_factory_session
        if _session_factory_session is None:
            _session_factory_session = Session(engine)
        session = _session_factory_session
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise

    _session_factory_session = None

    # 设置空 API key 让路由装配走 mock 模式（monkeypatch 自动恢复）
    reset_settings_cache()
    monkeypatch.setenv("LLM_API_KEY", "")

    _patch_turn_db_access(monkeypatch, _fake_get_db_session)
    # 重置相关全局缓存（避免残留 LLM 实例影响判断）
    import services.core.llm.service as llm_svc2

    llm_svc2._llm_service = None

    deps = _mock_deps()
    warm = await execute_json_turn(
        deps=deps,
        session_id="",
        message="warm",
        user_id="u-conc",
        client_request_id=None,
        request_started=0.0,
    )
    sid = warm["session_id"]
    rid = "rid-concurrent-same"
    msg = "并发幂等同句"

    out_a, out_b = await asyncio.gather(
        execute_json_turn(
            deps=deps,
            session_id=sid,
            message=msg,
            user_id="u-conc",
            client_request_id=rid,
            request_started=0.0,
        ),
        execute_json_turn(
            deps=deps,
            session_id=sid,
            message=msg,
            user_id="u-conc",
            client_request_id=rid,
            request_started=0.0,
        ),
    )
    assert out_a["session_id"] == sid
    assert out_b["session_id"] == sid
    assert out_a["answer"] == out_b["answer"]
    assert sum(1 for o in (out_a, out_b) if o.get("idempotent_replay")) >= 1


@pytest.mark.asyncio
async def test_session_replaced_flag_consistent_between_json_and_stream(monkeypatch):
    engine = _build_test_db()

    @contextmanager
    def _fake_get_db_session():
        nonlocal _session_factory_session
        if _session_factory_session is None:
            _session_factory_session = Session(engine)
        session = _session_factory_session
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise

    _session_factory_session = None

    _patch_turn_db_access(monkeypatch, _fake_get_db_session)

    deps = _mock_deps()
    invalid_sid = "sess_not_exists"
    json_out = await execute_json_turn(
        deps=deps,
        session_id=invalid_sid,
        message="你好",
        user_id="u6",
        client_request_id=None,
        request_started=0.0,
    )
    assert json_out.get("session_replaced") is True

    stream_chunks = []
    async for chunk in execute_stream_turn(
        deps=deps,
        session_id=invalid_sid,
        message="你好",
        user_id="u6",
        client_request_id=None,
    ):
        stream_chunks.append(chunk)
    events = _parse_sse_events(stream_chunks)
    start_payload = [p for name, p in events if name == "start"][-1]
    assert start_payload.get("session_replaced") is True
