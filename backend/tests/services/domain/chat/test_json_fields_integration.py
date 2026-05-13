"""验证 SQLAlchemy JSON 类型字段能正常插入/读回。"""

from sqlmodel import Session, SQLModel, create_engine
from models.db_models import DocumentModel, MessageModel, SessionModel, KnowledgeChunkModel
from models.zsb_data_models import ZsbExaminationMajorRowModel


def test_json_fields_roundtrip():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as db:
        doc = DocumentModel(document_id="doc_1", title="Test", meta={"key": "val", "num": 42})
        db.add(doc)
        db.commit()
        db.refresh(doc)
        assert doc.meta == {"key": "val", "num": 42}

        sess = SessionModel(session_id="sess_1", meta={"foo": "bar"})
        db.add(sess)
        db.commit()
        db.refresh(sess)
        assert sess.meta == {"foo": "bar"}

        msg = MessageModel(
            message_id="msg_1",
            session_id="sess_1",
            role="assistant",
            content="hello",
            sources=[{"title": "Doc A", "relevance_score": 0.9}],
        )
        db.add(msg)
        db.commit()
        db.refresh(msg)
        assert msg.sources == [{"title": "Doc A", "relevance_score": 0.9}]

        chunk = KnowledgeChunkModel(
            chunk_id="chunk_1",
            document_id="doc_1",
            content="text",
            meta={"pos": 1},
        )
        db.add(chunk)
        db.commit()
        db.refresh(chunk)
        assert chunk.meta == {"pos": 1}

        row = ZsbExaminationMajorRowModel(
            zsb_dataset_id=1,
            ingest_run_id=1,
            university_code="U001",
            university_name="Test Univ",
            enrollment_major_code="M001",
            enrollment_major="CS",
            subjects=[{"subject": "A", "subjectName": "Math"}],
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        assert row.subjects == [{"subject": "A", "subjectName": "Math"}]
