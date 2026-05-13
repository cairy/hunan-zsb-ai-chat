"""ZSB 管理：仓储 list/update、ingest 运行列表（无管理 API 集成，避免引擎单例与鉴权）。"""

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from models.zsb_data_models import ZsbIngestRunModel, ZsbDatasetModel
from repositories.zsb_data_repo import (
    ZsbDataRepository,
    ZSB_DATASET_EXAMINATION,
    ZSB_DATASET_ENROLLMENT,
    ensure_default_datasets,
)


@pytest.fixture()
def engine_mem():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(eng)
    return eng


def test_list_update_and_ingest_runs(engine_mem):
    with Session(engine_mem) as s:
        ensure_default_datasets(s, default_base="https://zsb.hneao.cn/ks/")
        s.commit()
        r = ZsbDataRepository(s)
        rows = r.list_datasets()
        assert len(rows) >= 4
        m = r.update_dataset_by_fields(
            ZSB_DATASET_EXAMINATION, {"title": "测试标题-考试科目"}
        )
        assert m is not None
        assert m.title == "测试标题-考试科目"
        s.commit()

    with Session(engine_mem) as s:
        r = ZsbDataRepository(s)
        d_en = s.exec(
            select(ZsbDatasetModel).where(
                ZsbDatasetModel.dataset_key == ZSB_DATASET_ENROLLMENT
            )
        ).first()
        assert d_en
        n = r.replace_enrollment_schools(
            d_en.id,
            [
                {
                    "universityCode": "1",
                    "universityName": "A 校",
                }
            ],
            note="https://example/ingest",
        )
        assert n.row_count == 1
        s.commit()

    with Session(engine_mem) as s:
        r = ZsbDataRepository(s)
        pair = r.list_recent_ingest_runs(limit=5)
        assert len(pair) == 1
        run, k = pair[0]
        assert k == ZSB_DATASET_ENROLLMENT
        assert isinstance(run, ZsbIngestRunModel)
        assert run.internal_ingest_source_note == "https://example/ingest"
        f = r.list_recent_ingest_runs(
            limit=5, dataset_key=ZSB_DATASET_EXAMINATION
        )
        assert f == []


def test_update_unknown_key_returns_none(engine_mem):
    with Session(engine_mem) as s:
        r = ZsbDataRepository(s)
        assert r.update_dataset_by_fields("nope", {"title": "x"}) is None


def test_run_sync_by_target_rejects_garbage():
    from services.domain.zsb.ingest import run_sync_by_target

    with pytest.raises(ValueError, match="不支持的 target"):
        run_sync_by_target("not-a-target", verify_ssl=True)
