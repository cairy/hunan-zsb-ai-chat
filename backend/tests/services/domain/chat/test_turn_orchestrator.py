"""turn_orchestrator 与专本表（无网络，意图 mock）。"""

import uuid
from typing import Any, Dict, List

import pytest

from config.typed_settings import reset_settings_cache
from sqlmodel import Session, SQLModel, create_engine, select

from models.db_models import SessionModel
from models.zsb_data_models import (
    ZsbDatasetModel,
    ZsbZydkRowModel,
)
from models.zsb_data_models import ZsbIngestRunModel
from repositories.zsb_data_repo import (
    ZSB_DATASET_ZYDK,
    ensure_default_datasets,
)
from services.core.types import RecognizedIntent
from services.domain.chat.turn.intent_router import run_resolve
from services.domain.intent.pipeline import (
    reset_intent_routing_caches_for_tests,
)
from services.domain.intent.slot_detection import (
    reset_slot_registries_for_tests,
)
from services.domain.intent.types import PRIMARY_RAG, PRIMARY_ZYDK


@pytest.fixture(autouse=True)
def _reset_intent_routing_singletons():
    """避免意图 YAML 缓存导致「范例检索短路」与 mock LLM 路径混淆。"""
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()
    reset_slot_registries_for_tests()
    yield
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()
    reset_slot_registries_for_tests()


@pytest.fixture()
def disable_intent_yaml_files(monkeypatch: pytest.MonkeyPatch):
    """强制走意图 JSON mock（无固定句式、无范例向量命中）。"""
    monkeypatch.setenv("INTENT_PATTERN_YAML_PATH", "/__nonexistent__/intent_patterns.yaml")
    monkeypatch.setenv("INTENT_EXAMPLES_YAML_PATH", "/__nonexistent__/intent_examples.yaml")
    reset_settings_cache()
    reset_intent_routing_caches_for_tests()


class _MockIntentZydk:
    def __init__(self, out: RecognizedIntent):
        self._out = out

    async def understand(
        self, user_text: str, session_hint: Dict[str, Any]
    ) -> List[RecognizedIntent]:
        return [self._out]


class _RagOnly:
    async def understand(
        self, user_text: str, session_hint: Dict[str, Any]
    ) -> List[RecognizedIntent]:
        return [RecognizedIntent(primary=PRIMARY_RAG, confidence=0.5, raw_model_usage={})]


@pytest.fixture()
def zydk_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        ensure_default_datasets(s, default_base="https://zsb.hneao.cn/ks/")
        d = s.exec(
            select(ZsbDatasetModel).where(ZsbDatasetModel.dataset_key == ZSB_DATASET_ZYDK)
        ).first()
        assert d
        r = ZsbIngestRunModel(
            zsb_dataset_id=d.id,
            ingest_status="ok",
            row_count=1,
            internal_ingest_source_note="t",
        )
        s.add(r)
        s.commit()
        s.refresh(r)
        row = ZsbZydkRowModel(
            zsb_dataset_id=d.id,
            ingest_run_id=r.id,
            zkzy="410118 种子生产与经营",
            zkdl="农林牧渔大类",
            bkdl="",
            bkzy="90102 农学",
            yxs="",
            yxmd="",
        )
        s.add(row)
        s.commit()
        yield s


@pytest.mark.asyncio
async def test_zydk_hits_after_mock_intent(
    zydk_db: Session, monkeypatch, disable_intent_yaml_files
):
    sm = SessionModel(
        session_id=f"sess_{uuid.uuid4().hex[:12]}",
        status="active",
        message_count=0,
    )
    zydk_db.add(sm)
    zydk_db.commit()
    zydk_db.refresh(sm)
    monkeypatch.setenv("INTENT_LLM_ENABLED", "true")
    reset_settings_cache()
    hint = "种子生产与经营"
    mock_b = _MockIntentZydk(
        RecognizedIntent(
            primary=PRIMARY_ZYDK,
            slots={"zkzy_hint": hint, "major": hint},
            confidence=0.9,
            raw_model_usage={
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "total_tokens": 15,
            },
        )
    )
    out = await run_resolve(
        db_session=zydk_db,
        session_row=sm,
        user_text=f"{hint}可以报考哪些专业",
        intent_backend=mock_b,
        llm_service=None,
    )
    assert out.handled
    assert "农学" in out.answer
    assert not out.use_rag
    u = out.intent_usage
    assert u.get("total_tokens", 0) == 15


@pytest.mark.asyncio
async def test_rag_falls_through_when_intent_says_rag(
    zydk_db: Session, monkeypatch, disable_intent_yaml_files
):
    sm = SessionModel(
        session_id=f"sess_{uuid.uuid4().hex[:12]}",
        status="active",
        message_count=0,
    )
    zydk_db.add(sm)
    zydk_db.commit()
    zydk_db.refresh(sm)
    monkeypatch.setenv("INTENT_LLM_ENABLED", "true")
    reset_settings_cache()
    out = await run_resolve(
        db_session=zydk_db,
        session_row=sm,
        user_text="种子生产与经营可以报考哪些专业",
        intent_backend=_RagOnly(),
        llm_service=None,
    )
    assert not out.handled
    assert out.use_rag
