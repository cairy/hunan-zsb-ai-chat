"""turn_orchestrator 与专本表（无网络，意图 mock）。"""

import json
import uuid
from typing import Any, Dict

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
from services.domain.chat.turn.intent_router import run_resolve
from services.domain.intent.slot_detection import (
    reset_slot_registries_for_tests,
)


@pytest.fixture(autouse=True)
def _reset_intent_singletons():
    reset_settings_cache()
    reset_slot_registries_for_tests()
    yield
    reset_settings_cache()
    reset_slot_registries_for_tests()


class _MockLLM:
    """模拟 LLM 服务，返回预设的 JSON 分类结果。"""

    def __init__(self, response_data: Dict[str, Any], usage: Dict[str, int] | None = None):
        self._response = response_data
        self._usage = usage or {
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
        }

    async def chat_completion(self, **kwargs) -> Dict[str, Any]:
        return {
            "answer": json.dumps(self._response),
            "usage": self._usage,
        }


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
async def test_zydk_hits_after_mock_intent(zydk_db: Session):
    sm = SessionModel(
        session_id=f"sess_{uuid.uuid4().hex[:12]}",
        status="active",
        message_count=0,
    )
    zydk_db.add(sm)
    zydk_db.commit()
    zydk_db.refresh(sm)

    hint = "种子生产与经营"
    mock_llm = _MockLLM({
        "intent_type": "data_query",
        "primary": "zydk",
        "slots": {"zkzy_hint": hint},
        "rag_query": "",
        "reasoning": "用户询问专科专业能报考哪些本科专业",
    })

    out = await run_resolve(
        db_session=zydk_db,
        session_row=sm,
        user_text=f"{hint}可以报考哪些专业",
        llm_service=mock_llm,
    )
    assert out.handled
    assert "农学" in out.answer
    assert not out.use_rag
    u = out.intent_usage
    assert u.get("total_tokens", 0) == 15


@pytest.mark.asyncio
async def test_rag_falls_through_when_intent_says_rag(zydk_db: Session):
    sm = SessionModel(
        session_id=f"sess_{uuid.uuid4().hex[:12]}",
        status="active",
        message_count=0,
    )
    zydk_db.add(sm)
    zydk_db.commit()
    zydk_db.refresh(sm)

    mock_llm = _MockLLM({
        "intent_type": "knowledge_query",
        "primary": "rag",
        "slots": {},
        "rag_query": "种子生产与经营可以报考哪些专业",
        "reasoning": "需要进一步判断",
    })

    out = await run_resolve(
        db_session=zydk_db,
        session_row=sm,
        user_text="种子生产与经营可以报考哪些专业",
        llm_service=mock_llm,
    )
    assert not out.handled
    assert out.use_rag
