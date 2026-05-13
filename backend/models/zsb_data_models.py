"""
湖南省专升本平台结构化真值表（与 `zsb_ingest` 拉取的公开接口 JSON 字段对应）。

- 不单独建「招生年度」列；政策年度由运营侧在别处约定，数据新鲜度以 `ZsbIngestRunModel.fetched_at` 为准。
- `dataset_key` 与 `repositories.zsb_data_repo` 中常量（如 `ZSB_DATASET_EXAMINATION`）一一对应，供对话路由与查表选库。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON
from sqlmodel import Field, SQLModel

# --- 数据集元数据 + 用户自助页 ---


class ZsbDatasetModel(SQLModel, table=True):
    """
    一类业务数据集的配置行（招生院校/考试科目/日程/专本对应等）。

    对话层用 `dataset_key` 选表；`user_self_service_url` 等面向考生说明与跳转自省考平台。
    """

    __tablename__ = "zsb_datasets"

    id: Optional[int] = Field(default=None, primary_key=True, description="主键")
    dataset_key: str = Field(
        index=True,
        unique=True,
        max_length=64,
        description="业务键，与代码常量一致（如 hneao_examination_subjects），不可随意改名",
    )
    title: str = Field(
        max_length=256, description="数据集在后台与提示中的短标题，如「各招生专业考试科目」"
    )
    user_self_service_url: str = Field(
        max_length=512, description="考生自助查询入口（通常省平台子路径，缺数据时也会引导此 URL）"
    )
    user_howto_steps: Optional[str] = Field(
        default=None,
        description="操作步骤长文案，可为 Markdown；用于澄清话术、引导上平台后如何点选",
    )
    short_hint: Optional[str] = Field(
        default=None,
        max_length=512,
        description="一句话提示，可展示在端上快捷说明",
    )
    created_at: datetime = Field(
        default_factory=datetime.utcnow, description="行创建时间"
    )
    updated_at: datetime = Field(
        default_factory=datetime.utcnow, description="行最后更新时间"
    )


class ZsbIngestRunModel(SQLModel, table=True):
    """
    某次对指定数据集「全量替换」写入的操作记录，便于排查同步时间与行数。

    成功或失败都留痕；`internal_ingest_source_note` 通常存源接口 URL 供内部分析，不直出给考生。
    """

    __tablename__ = "zsb_ingest_runs"

    id: Optional[int] = Field(default=None, primary_key=True, description="主键")
    zsb_dataset_id: int = Field(
        foreign_key="zsb_datasets.id", index=True, description="对应哪一类数据集"
    )
    fetched_at: datetime = Field(
        default_factory=datetime.utcnow, index=True, description="本运行拉数完成/落库时间"
    )
    ingest_status: str = Field(
        default="ok",
        max_length=32,
        description="同步结果：ok、failed 等，与 ETL/后台约定一致",
    )
    row_count: int = Field(
        default=0, description="本运行写入的事实行数量（以 replace 后为准）"
    )
    internal_ingest_source_note: Optional[str] = Field(
        default=None,
        max_length=256,
        description="内联备注，常见为源 API 或说明，不用于对话展示",
    )


# --- 事实行 ---


class ZsbSchoolRowModel(SQLModel, table=True):
    """
    招生院校清单（对省平台 getEnrollmentSchools 等结构的一行）。

    与 `ZSB_DATASET_ENROLLMENT` 对应，用于院校解析、引导链接。
    """

    __tablename__ = "zsb_school_rows"

    id: Optional[int] = Field(default=None, primary_key=True, description="主键")
    zsb_dataset_id: int = Field(foreign_key="zsb_datasets.id", index=True, description="所属数据集 id")
    ingest_run_id: int = Field(foreign_key="zsb_ingest_runs.id", index=True, description="由哪次同步产生")
    university_code: str = Field(
        index=True, max_length=32, description="院校招生代码，与省平台一致"
    )
    university_name: str = Field(
        index=True, max_length=256, description="院校全名，用于展示与匹配"
    )
    official_website: Optional[str] = Field(
        default=None, description="对应 JSON officialWebsite 官网"
    )
    enrollment_charter_url: Optional[str] = Field(
        default=None, description="对应 JSON enrollmentCharter 招生章程链接"
    )
    syllabus_url: Optional[str] = Field(
        default=None, description="对应 JSON syllabus 考试大纲等链接"
    )


class ZsbExaminationMajorRowModel(SQLModel, table=True):
    """
    按院校+招生专业维度的考试科目（对 examinationSubjects 列表的一行）。

    对 `ZSB_DATASET_EXAMINATION`；`subjects` 存 `subjectVOS` 的 JSON 数组。
    """

    __tablename__ = "zsb_examination_major_rows"

    id: Optional[int] = Field(default=None, primary_key=True, description="主键")
    zsb_dataset_id: int = Field(foreign_key="zsb_datasets.id", index=True, description="所属数据集 id")
    ingest_run_id: int = Field(foreign_key="zsb_ingest_runs.id", index=True, description="由哪次同步产生")
    university_code: str = Field(
        index=True, max_length=32, description="院校招生代码，与上表一致"
    )
    university_name: str = Field(
        max_length=256, description="院校名称（接口字段 universityName）"
    )
    enrollment_major_code: str = Field(
        index=True, max_length=64, description="招生专业代码 enrollmentMajorCode"
    )
    enrollment_major: str = Field(
        max_length=512, description="招生专业名称 enrollmentMajor"
    )
    subjects: List[Dict[str, Any]] = Field(
        default_factory=list,
        sa_type=JSON,
        description="subjectVOS 原样序列化，供解析；人读可经 format_subjects 展平",
    )

    @staticmethod
    def format_subjects(subject_vos: List[dict]) -> str:
        """与 fetch_examination_subjects_markdown 一致的人读串（便于直接展示）。"""
        parts: List[str] = []
        for vo in subject_vos or []:
            lab = str(vo.get("subject") or "").strip()
            name = str(vo.get("subjectName") or "").strip()
            if lab and name:
                parts.append(f"{lab}：{name}")
            elif name:
                parts.append(name)
            elif lab:
                parts.append(lab)
        return "；".join(parts) if parts else "—"


class ZsbScheduleRowModel(SQLModel, table=True):
    """
    关键日程/阶段行（对 getKeySchedule 等 data 列表的一条）。

    对 `ZSB_DATASET_SCHEDULE`；时间字段在源接口中可能为展示串，以平台为准。
    """

    __tablename__ = "zsb_schedule_rows"

    id: Optional[int] = Field(default=None, primary_key=True, description="主键")
    zsb_dataset_id: int = Field(foreign_key="zsb_datasets.id", index=True, description="所属数据集 id")
    ingest_run_id: int = Field(foreign_key="zsb_ingest_runs.id", index=True, description="由哪次同步产生")
    stage_code: Optional[str] = Field(
        default=None, max_length=32, index=True, description="阶段编码 stageCode，可空"
    )
    stage_name: str = Field(
        index=True, max_length=256, description="阶段名称 stageName，用于列表与筛选"
    )
    zyzj: Optional[str] = Field(
        default=None, max_length=8, description="学制等 zyzj，以接口为准，可空"
    )
    stage_start_time: Optional[str] = Field(
        default=None, description="开始时间/展示串 stageStartTime"
    )
    stage_end_time: Optional[str] = Field(
        default=None, description="结束时间/展示串 stageEndTime"
    )
    time_expression: Optional[str] = Field(
        default=None, description="时间说明 timeExpression，如非区间描述"
    )


class ZsbZydkRowModel(SQLModel, table=True):
    """
    专本专业对应关系表一行（zydk list 接口 rows 的一条）。

    对 `ZSB_DATASET_ZYDK`；专科/本科专业与门类字段名与源 JSON 对齐。
    """

    __tablename__ = "zsb_zydk_rows"

    id: Optional[int] = Field(default=None, primary_key=True, description="主键")
    zsb_dataset_id: int = Field(foreign_key="zsb_datasets.id", index=True, description="所属数据集 id")
    ingest_run_id: int = Field(foreign_key="zsb_ingest_runs.id", index=True, description="由哪次同步产生")
    zkzy: str = Field(index=True, max_length=512, description="专科专业 zkzy")
    zkdl: Optional[str] = Field(default=None, description="专科专业大类 zkdl，可空")
    bkdl: Optional[str] = Field(default=None, description="本科大类 bkdl，可空")
    bkzy: str = Field(index=True, max_length=512, description="本科专业 bkzy")
    yxs: Optional[str] = Field(default=None, description="应修说明等 yxs，可空")
    yxmd: Optional[str] = Field(
        default=None, description="院校/面向说明 yxmd 等，可空"
    )


class ZsbCompetitionExemptionRowModel(SQLModel, table=True):
    """
    免试竞赛赛项与专科专业类对应关系表（附件4）。

    对 `ZSB_DATASET_COMPETITION_EXEMPTION`；赛项数据来自政策文件附件，非省平台 API。
    """

    __tablename__ = "zsb_competition_exemption_rows"

    id: Optional[int] = Field(default=None, primary_key=True, description="主键")
    zsb_dataset_id: int = Field(foreign_key="zsb_datasets.id", index=True, description="所属数据集 id")
    ingest_run_id: int = Field(foreign_key="zsb_ingest_runs.id", index=True, description="由哪次同步产生")
    competition_number: int = Field(description="赛项编号")
    competition_category: str = Field(max_length=64, description="类别：省赛/国赛赛项、省特赛项、世校赛赛道等")
    competition_name: str = Field(index=True, max_length=256, description="赛道/赛项名称")
    major_category_code: str = Field(index=True, max_length=32, description="专业类代码")
    major_category_name: str = Field(index=True, max_length=128, description="对应专业类名称")


class ZsbSchoolAliasModel(SQLModel, table=True):
    """
    用户口语/简称到招生院校 `university_code` 的别名，用于实体解析补全（可选、可空表）。

    由 ETL 或后续管理功能批量维护；首版可不灌数据。
    """

    __tablename__ = "zsb_school_alias"

    id: Optional[int] = Field(default=None, primary_key=True, description="主键")
    university_code: str = Field(
        index=True, max_length=32, description="标准招生院校代码"
    )
    alias: str = Field(
        index=True, max_length=128, description="别称/简称/常见误写，匹配时忽略或大小写依实现"
    )
