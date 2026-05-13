"""
结构化专升数据访问层。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlmodel import Session, select, col, or_

from models.zsb_data_models import (
    ZsbCompetitionExemptionRowModel,
    ZsbDatasetModel,
    ZsbIngestRunModel,
    ZsbSchoolRowModel,
    ZsbExaminationMajorRowModel,
    ZsbScheduleRowModel,
    ZsbZydkRowModel,
)


# 与 plan / scripts 中的 dataset_key 一致
ZSB_DATASET_ENROLLMENT = "hneao_enrollment_schools"
ZSB_DATASET_EXAMINATION = "hneao_examination_subjects"
ZSB_DATASET_SCHEDULE = "hneao_key_schedule"
ZSB_DATASET_ZYDK = "hneao_zydk"
ZSB_DATASET_COMPETITION_EXEMPTION = "hneao_competition_exemption"

DEFAULT_HNEAO_KS_BASE = "https://zsb.hneao.cn/ks/"


@dataclass
class ZsbQueryResult:
    found: bool
    payload: Dict[str, Any]
    dataset_key: str
    # 给前端的轻量来源说明
    source_meta: Optional[Dict[str, Any]] = None


class ZsbDataRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_dataset_by_key(self, dataset_key: str) -> Optional[ZsbDatasetModel]:
        st = select(ZsbDatasetModel).where(ZsbDatasetModel.dataset_key == dataset_key)
        return self.session.exec(st).first()

    def get_or_create_dataset(
        self,
        dataset_key: str,
        title: str,
        user_self_service_url: str,
        user_howto_steps: Optional[str] = None,
        short_hint: Optional[str] = None,
    ) -> ZsbDatasetModel:
        m = self.get_dataset_by_key(dataset_key)
        if m:
            return m
        m = ZsbDatasetModel(
            dataset_key=dataset_key,
            title=title,
            user_self_service_url=user_self_service_url,
            user_howto_steps=user_howto_steps,
            short_hint=short_hint,
        )
        self.session.add(m)
        self.session.flush()
        return m

    def list_datasets(self) -> List[ZsbDatasetModel]:
        """按 id 升序列出全部数据集元数据行。"""
        st = select(ZsbDatasetModel).order_by(col(ZsbDatasetModel.id))  # type: ignore
        return list(self.session.exec(st).all())

    _UPDATABLE_DATASET_FIELDS = frozenset(
        ("title", "user_self_service_url", "user_howto_steps", "short_hint")
    )

    def update_dataset_by_fields(
        self, dataset_key: str, data: Dict[str, Any]
    ) -> Optional[ZsbDatasetModel]:
        """
        仅更新 `data` 中出现的键；键必须在 `_UPDATABLE_DATASET_FIELDS` 内。不可改 dataset_key。
        """
        m = self.get_dataset_by_key(dataset_key)
        if not m:
            return None
        for k, v in data.items():
            if k in self._UPDATABLE_DATASET_FIELDS:
                setattr(m, k, v)
        m.updated_at = datetime.utcnow()
        self.session.add(m)
        self.session.flush()
        return m

    def list_recent_ingest_runs(
        self,
        limit: int = 50,
        dataset_key: Optional[str] = None,
    ) -> List[Tuple[ZsbIngestRunModel, str]]:
        """
        最近同步记录，带 `dataset_key`。按 fetched_at 降序。
        """
        limit = max(1, min(limit, 200))
        st = (
            select(ZsbIngestRunModel, ZsbDatasetModel)
            .join(
                ZsbDatasetModel,
                ZsbIngestRunModel.zsb_dataset_id == ZsbDatasetModel.id,  # type: ignore
            )
            .order_by(col(ZsbIngestRunModel.fetched_at).desc())  # type: ignore
        )
        if dataset_key and str(dataset_key).strip():
            st = st.where(ZsbDatasetModel.dataset_key == dataset_key.strip())
        st = st.limit(limit)
        out: List[Tuple[ZsbIngestRunModel, str]] = []
        for run, ds in self.session.exec(st).all():
            out.append((run, ds.dataset_key))
        return out

    def get_latest_ingest_run(
        self, zsb_dataset_id: int, ok_only: bool = True
    ) -> Optional[ZsbIngestRunModel]:
        st = select(ZsbIngestRunModel).where(
            ZsbIngestRunModel.zsb_dataset_id == zsb_dataset_id
        )
        if ok_only:
            st = st.where(ZsbIngestRunModel.ingest_status == "ok")
        st = st.order_by(col(ZsbIngestRunModel.fetched_at).desc())  # type: ignore
        return self.session.exec(st).first()

    def _purge_fact_for_dataset(self, zsb_dataset_id: int) -> None:
        for model in (
            ZsbCompetitionExemptionRowModel,
            ZsbSchoolRowModel,
            ZsbExaminationMajorRowModel,
            ZsbScheduleRowModel,
            ZsbZydkRowModel,
        ):
            rows = self.session.exec(
                select(model).where(model.zsb_dataset_id == zsb_dataset_id)
            ).all()
            for r in rows:
                self.session.delete(r)
        old_ing = self.session.exec(
            select(ZsbIngestRunModel).where(
                ZsbIngestRunModel.zsb_dataset_id == zsb_dataset_id
            )
        ).all()
        for r in old_ing:
            self.session.delete(r)
        self.session.flush()

    def replace_enrollment_schools(
        self, zsb_dataset_id: int, rows: Sequence[Dict[str, Any]], note: str = ""
    ) -> ZsbIngestRunModel:
        """全量替换招生院校行。"""
        return self._replace_impl(
            zsb_dataset_id,
            [
                ZsbSchoolRowModel(
                    zsb_dataset_id=zsb_dataset_id,
                    ingest_run_id=0,  # filled below
                    university_code=str(r.get("universityCode", "")).strip(),
                    university_name=str(r.get("universityName", "")).strip(),
                    official_website=(r.get("officialWebsite") or None),
                    enrollment_charter_url=(r.get("enrollmentCharter") or None),
                    syllabus_url=(r.get("syllabus") or None),
                )
                for r in rows
                if str(r.get("universityCode", "")).strip()
            ],
            note=note,
        )

    def _replace_impl(
        self,
        zsb_dataset_id: int,
        orm_rows: list,
        note: str = "",
    ) -> ZsbIngestRunModel:
        self._purge_fact_for_dataset(zsb_dataset_id)
        run = ZsbIngestRunModel(
            zsb_dataset_id=zsb_dataset_id,
            fetched_at=datetime.utcnow(),
            ingest_status="ok",
            row_count=0,
            internal_ingest_source_note=note or None,
        )
        self.session.add(run)
        self.session.flush()
        for o in orm_rows:
            o.ingest_run_id = run.id  # type: ignore
            o.zsb_dataset_id = zsb_dataset_id  # type: ignore
            self.session.add(o)
        run.row_count = len(orm_rows)
        return run

    def replace_examination_majors(
        self, zsb_dataset_id: int, data_obj: Dict[str, Any], note: str
    ) -> ZsbIngestRunModel:
        ex_list = list(data_obj.get("examinationSubjectsVOList") or [])
        orm_rows: list = []
        for r in ex_list:
            voc = r.get("subjectVOS") or []
            ucode = str(r.get("universityCode", "")).strip()
            mcode = str(r.get("enrollmentMajorCode", "")).strip()
            if not ucode or not mcode:
                continue
            orm_rows.append(
                ZsbExaminationMajorRowModel(
                    zsb_dataset_id=0,
                    ingest_run_id=0,
                    university_code=ucode,
                    university_name=str(r.get("universityName", "")).strip(),
                    enrollment_major_code=mcode,
                    enrollment_major=str(r.get("enrollmentMajor", "")).strip(),
                    subjects=voc,
                )
            )
        return self._replace_impl(zsb_dataset_id, orm_rows, note=note)

    def replace_schedule(
        self, zsb_dataset_id: int, rows: Sequence[Dict[str, Any]], note: str
    ) -> ZsbIngestRunModel:
        orm = [
            ZsbScheduleRowModel(
                zsb_dataset_id=0,
                ingest_run_id=0,
                stage_code=str(r.get("stageCode") or "") or None,
                stage_name=str(r.get("stageName", "")).strip(),
                zyzj=str(r.get("zyzj") or "") or None,
                stage_start_time=str(r.get("stageStartTime") or "") or None,
                stage_end_time=str(r.get("stageEndTime") or "") or None,
                time_expression=str(r.get("timeExpression") or "") or None,
            )
            for r in rows
        ]
        return self._replace_impl(zsb_dataset_id, orm, note=note)

    def replace_zydk(
        self, zsb_dataset_id: int, rows: Sequence[Dict[str, Any]], note: str
    ) -> ZsbIngestRunModel:
        orm = [
            ZsbZydkRowModel(
                zsb_dataset_id=0,
                ingest_run_id=0,
                zkzy=str(r.get("zkzy", "")).strip(),
                zkdl=(str(r.get("zkdl", "") or None)),
                bkdl=(str(r.get("bkdl", "") or None)),
                bkzy=str(r.get("bkzy", "")).strip(),
                yxs=str(r.get("yxs", "") or None),
                yxmd=str(r.get("yxmd", "") or None),
            )
            for r in rows
            if str(r.get("zkzy", "")).strip() and str(r.get("bkzy", "")).strip()
        ]
        return self._replace_impl(zsb_dataset_id, orm, note=note)

    def list_school_rows(self, zsb_dataset_id: int) -> List[ZsbSchoolRowModel]:
        st = select(ZsbSchoolRowModel).where(
            ZsbSchoolRowModel.zsb_dataset_id == zsb_dataset_id
        )
        return list(self.session.exec(st).all())

    def find_school_by_name_exact(
        self, zsb_dataset_id: int, name: str
    ) -> Optional[ZsbSchoolRowModel]:
        """精确等于 university_name（strip 后比较）。用于消除"湖南中医药大学" vs
        "湖南中医药大学湘杏学院" 这类 substring 多义；先精确，再 substring 模糊。"""
        n = (name or "").strip()
        if not n:
            return None
        st = select(ZsbSchoolRowModel).where(
            ZsbSchoolRowModel.zsb_dataset_id == zsb_dataset_id,
            ZsbSchoolRowModel.university_name == n,
        )
        return self.session.exec(st).first()

    def find_schools_by_name_substring(
        self, zsb_dataset_id: int, part: str, limit: int = 12
    ) -> List[ZsbSchoolRowModel]:
        part = (part or "").strip()
        if len(part) < 2:
            return []
        st = (
            select(ZsbSchoolRowModel)
            .where(ZsbSchoolRowModel.zsb_dataset_id == zsb_dataset_id)
            .where(
                col(ZsbSchoolRowModel.university_name).like(f"%{part}%")
            )  # type: ignore
        )
        rows = self.session.exec(st).all()
        return list(rows)[:limit]

    def find_school_by_code(
        self, zsb_dataset_id: int, code: str
    ) -> Optional[ZsbSchoolRowModel]:
        st = select(ZsbSchoolRowModel).where(
            ZsbSchoolRowModel.zsb_dataset_id == zsb_dataset_id,
            ZsbSchoolRowModel.university_code == code.strip(),
        )
        return self.session.exec(st).first()

    def get_exam_row(
        self,
        zsb_dataset_id: int,
        university_code: str,
        enrollment_major_code: str,
    ) -> Optional[ZsbExaminationMajorRowModel]:
        st = select(ZsbExaminationMajorRowModel).where(
            ZsbExaminationMajorRowModel.zsb_dataset_id == zsb_dataset_id,
            ZsbExaminationMajorRowModel.university_code == university_code.strip(),
            ZsbExaminationMajorRowModel.enrollment_major_code
            == enrollment_major_code.strip(),
        )
        return self.session.exec(st).first()

    def find_exam_majors_for_school(
        self,
        zsb_dataset_id: int,
        university_code: str,
        major_substring: Optional[str] = None,
        limit: int = 32,
    ) -> List[ZsbExaminationMajorRowModel]:
        st = select(ZsbExaminationMajorRowModel).where(
            ZsbExaminationMajorRowModel.zsb_dataset_id == zsb_dataset_id,
            ZsbExaminationMajorRowModel.university_code == university_code.strip(),
        )
        if major_substring and str(major_substring).strip():
            ms = str(major_substring).strip()
            st = st.where(
                or_(
                    col(ZsbExaminationMajorRowModel.enrollment_major).like(f"%{ms}%"),  # type: ignore
                    col(ZsbExaminationMajorRowModel.enrollment_major_code).like(  # type: ignore
                        f"%{ms}%"
                    ),
                )
            )
        rows = self.session.exec(st).all()
        return list(rows)[:limit]

    def count_exam_rows(self, zsb_dataset_id: int) -> int:
        st = select(ZsbExaminationMajorRowModel).where(
            ZsbExaminationMajorRowModel.zsb_dataset_id == zsb_dataset_id
        )
        return len(list(self.session.exec(st).all()))

    def list_schedule(
        self, zsb_dataset_id: int, stage_hint: Optional[str] = None
    ) -> List[ZsbScheduleRowModel]:
        st = select(ZsbScheduleRowModel).where(
            ZsbScheduleRowModel.zsb_dataset_id == zsb_dataset_id
        )
        rows = list(self.session.exec(st).all())
        if not stage_hint or not str(stage_hint).strip():
            return rows
        hint = str(stage_hint).strip()
        out = [
            r
            for r in rows
            if hint in (r.stage_name or "") or (r.stage_code and hint in r.stage_code)
        ]
        return out if out else rows

    def search_zydk(
        self,
        zsb_dataset_id: int,
        zkzy_hint: str,
        bkzy_hint: Optional[str] = None,
        limit: int = 20,
    ) -> List[ZsbZydkRowModel]:
        st = select(ZsbZydkRowModel).where(
            ZsbZydkRowModel.zsb_dataset_id == zsb_dataset_id
        )
        rows = self.session.exec(st).all()
        h1 = (zkzy_hint or "").strip()
        h2 = (bkzy_hint or "").strip()
        res: list = []
        for r in rows:
            if h1 and h1 in (r.zkzy or ""):
                if not h2 or h2 in (r.bkzy or ""):
                    res.append(r)
            elif h1 and h1 in (r.bkzy or ""):
                if not h2 or h2 in (r.zkzy or ""):
                    res.append(r)
            if len(res) >= limit:
                break
        if not res and h1:
            for r in rows:
                if h1 in (f"{r.zkzy}{r.bkzy}{r.yxmd or ''}"):
                    res.append(r)
                if len(res) >= limit:
                    break
        return res[:limit]

    def replace_competition_exemption(
        self, zsb_dataset_id: int, rows: Sequence[Dict[str, Any]], note: str
    ) -> ZsbIngestRunModel:
        """全量替换免试竞赛赛项对应关系行。"""
        orm = [
            ZsbCompetitionExemptionRowModel(
                zsb_dataset_id=0,
                ingest_run_id=0,
                competition_number=int(r.get("competition_number", 0) or 0),
                competition_category=str(r.get("competition_category", "")).strip(),
                competition_name=str(r.get("competition_name", "")).strip(),
                major_category_code=str(r.get("major_category_code", "")).strip(),
                major_category_name=str(r.get("major_category_name", "")).strip(),
            )
            for r in rows
            if str(r.get("competition_name", "")).strip()
            and str(r.get("major_category_name", "")).strip()
        ]
        return self._replace_impl(zsb_dataset_id, orm, note=note)

    def search_competition_exemption(
        self,
        zsb_dataset_id: int,
        hint: str,
        search_by_major: bool = False,
        limit: int = 40,
    ) -> List[ZsbCompetitionExemptionRowModel]:
        """按赛项名或专业类名关键词查询免试竞赛对应关系。

        Args:
            hint: 查询关键词（赛项名或专业类名片段）
            search_by_major: 为 True 时优先匹配 major_category_name/code，
                             为 False 时优先匹配 competition_name
        """
        st = select(ZsbCompetitionExemptionRowModel).where(
            ZsbCompetitionExemptionRowModel.zsb_dataset_id == zsb_dataset_id
        )
        rows = list(self.session.exec(st).all())
        h = (hint or "").strip()
        if not h:
            return rows[:limit]

        res: list = []
        if search_by_major:
            for r in rows:
                if h in (r.major_category_name or "") or h in (r.major_category_code or ""):
                    res.append(r)
                if len(res) >= limit:
                    break
            if not res:
                for r in rows:
                    if h in (r.competition_name or ""):
                        res.append(r)
                    if len(res) >= limit:
                        break
        else:
            for r in rows:
                if h in (r.competition_name or ""):
                    res.append(r)
                if len(res) >= limit:
                    break
            if not res:
                for r in rows:
                    if h in (r.major_category_name or "") or h in (r.major_category_code or ""):
                        res.append(r)
                    if len(res) >= limit:
                        break
        return res


def ensure_default_datasets(session: Session, default_base: str = DEFAULT_HNEAO_KS_BASE) -> None:
    """若库中无元数据，插入四张 dataset 的默认行。"""
    r = ZsbDataRepository(session)
    specs: List[Tuple[str, str, str, Optional[str], Optional[str]]] = [
        (ZSB_DATASET_ENROLLMENT, "招生院校", default_base, None, None),
        (ZSB_DATASET_EXAMINATION, "各招生专业考试科目", default_base, "登录省专升本信息平台后，在相应栏目按院校、招生专业查询科目。", None),
        (ZSB_DATASET_SCHEDULE, "关键日程", default_base, "在平台首页或公告中查看当年度各阶段时间。", None),
        (ZSB_DATASET_ZYDK, "专本专业对应关系", default_base, "在专本专业对应关系查询栏目按专科或本科专业检索。", None),
        (ZSB_DATASET_COMPETITION_EXEMPTION, "免试竞赛赛项对应关系", default_base, "按赛项名称或专科专业类查询可参加的技能竞赛免试项目。", None),
    ]
    for key, title, url, howto, sh in specs:
        if not r.get_dataset_by_key(key):
            r.get_or_create_dataset(
                key, title, url, user_howto_steps=howto, short_hint=sh
            )
