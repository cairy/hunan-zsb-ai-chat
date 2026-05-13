"""结构化查询用户可见文案。"""

from .structured_query_messages import (
    StructuredQueryKind,
    append_platform_block,
    build_exam_hit_reply,
    clip_user_snippet,
    default_platform_url,
    format_enrollment_no_local_data,
    format_enrollment_success,
    format_exam_major_disambiguation,
    format_exam_new_intent_no_school,
    format_exam_pending_no_school,
    format_schedule_no_local_data,
    format_schedule_success,
    format_zydk_hits,
    format_zydk_platform_only,
    vocational_like_hint,
)

__all__ = [
    "StructuredQueryKind",
    "append_platform_block",
    "build_exam_hit_reply",
    "clip_user_snippet",
    "default_platform_url",
    "format_enrollment_no_local_data",
    "format_enrollment_success",
    "format_exam_major_disambiguation",
    "format_exam_new_intent_no_school",
    "format_exam_pending_no_school",
    "format_schedule_no_local_data",
    "format_schedule_success",
    "format_zydk_hits",
    "format_zydk_platform_only",
    "vocational_like_hint",
]
