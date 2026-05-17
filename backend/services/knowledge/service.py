"""知识服务：整合 RAG 检索、上下文构建与 Prompt 相关编排。

同包子模块职责见 ``services.knowledge`` 包 ``__init__.py``。
"""

from typing import Any, Dict, List, Optional, Tuple

from config.app import RAG_CONTEXT_MAX_LENGTH, RAG_TOP_K
from services.core.rag.indexing import IndexingPipeline, IndexingProgressFn
from services.core.rag.signals import (
    is_eligibility_focus_query,
    is_exam_subjects_focus_query,
    is_time_focus_query,
)
from services.core.rag.retrieval import (
    RetrievalResult,
    RetrievalService,
    get_retrieval_service,
    get_vector_store_stats,
    reset_vector_store,
)

from .budget import (
    _compute_eligibility_content_budgets,
    _compute_exam_subject_content_budgets,
    _compute_time_query_content_budgets,
    _rebalance_budgets_by_chunk_type,
)
from .chunk_filter import apply_rag_prompt_chunk_filters
from .excerpt import (
    _cap_exam_subject_table_to_sample_rows,
    _exam_subjects_user_named_school_or_major_code,
    _focus_eligibility_excerpt,
    _focus_examination_subjects_table_excerpt,
    _focus_schedule_excerpt,
)
from .reorder import (
    _drop_schedule_chunks_for_exam_subject_focus,
    _drop_schedule_chunks_for_operational_fee_query,
    _is_operational_fee_payment_howto_query,
    _reorder_chunks_for_query,
)
from .text_strip import _strip_loose_yaml_lines, _strip_yaml_frontmatter

# 测试与内部调用方从本模块导入以下符号；实现已迁至子模块。
__all__ = [
    "KnowledgeService",
    "apply_rag_prompt_chunk_filters",
    "_cap_exam_subject_table_to_sample_rows",
    "_drop_schedule_chunks_for_exam_subject_focus",
    "_drop_schedule_chunks_for_operational_fee_query",
    "_exam_subjects_user_named_school_or_major_code",
    "_focus_eligibility_excerpt",
    "_focus_examination_subjects_table_excerpt",
    "_is_operational_fee_payment_howto_query",
    "_reorder_chunks_for_query",
]


class KnowledgeService:
    """知识检索与 RAG 上下文构建门面；摘录/预算/重排/过滤见同包 ``excerpt``、``budget`` 等模块。"""

    def __init__(
        self,
        retrieval_service: Optional[RetrievalService] = None,
        indexing_pipeline: Optional[IndexingPipeline] = None
    ):
        """
        初始化知识服务

        Args:
            retrieval_service: 检索服务（默认新建）
            indexing_pipeline: 索引流水线（默认新建）
        """
        self._retrieval = retrieval_service or get_retrieval_service()
        self.indexing = indexing_pipeline or IndexingPipeline()

    async def retrieve(
        self,
        query: str,
        top_k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
        use_diversity: bool = False
    ) -> List[RetrievalResult]:
        """
        检索相关知识

        Args:
            query: 查询文本
            top_k: 返回结果数量
            filters: 过滤条件
            use_diversity: 是否使用多样性检索

        Returns:
            检索结果列表
        """
        if use_diversity:
            return await self._retrieval.search_with_diversity(
                query=query,
                top_k=top_k,
                filters=filters
            )
        else:
            out = await self._retrieval.search(
                query=query,
                top_k=top_k,
                filters=filters,
                return_context=False,
            )
            if isinstance(out, tuple):
                return out[0]
            return out

    async def search_for_rag(
        self,
        query: str,
        *,
        top_k: Optional[int] = None,
    ) -> Tuple[List[RetrievalResult], Any]:
        """
        RAG 专用检索：固定 ``return_context=True``，供编排层经门面调用，避免直访底层检索实现。
        """
        tk = top_k if top_k is not None else RAG_TOP_K
        out = await self._retrieval.search(
            query=query,
            top_k=tk,
            return_context=True,
        )
        return out

    def evaluate_retrieval_usability(
        self,
        results: List[RetrievalResult],
        context: str,
        sources: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        统一判定检索结果是否可用于政策回答（避免仅凭命中条数）。
        返回结构：
        {
          "usable": bool,
          "reason": str,
          "policy_chars": int,
          "non_empty_results": int,
          "valid_sources": int,
        }
        """
        if not results:
            return {
                "usable": False,
                "reason": "no_results",
                "policy_chars": 0,
                "non_empty_results": 0,
                "valid_sources": 0,
            }

        non_empty_results = [
            r for r in results if (r.content or "").strip()
        ]
        if not non_empty_results:
            return {
                "usable": False,
                "reason": "empty_result_content",
                "policy_chars": 0,
                "non_empty_results": 0,
                "valid_sources": 0,
            }

        valid_sources = [
            s
            for s in (sources or [])
            if (s.get("title") and s.get("title") != "未知文档")
        ]
        if not valid_sources:
            return {
                "usable": False,
                "reason": "invalid_source_metadata",
                "policy_chars": 0,
                "non_empty_results": len(non_empty_results),
                "valid_sources": 0,
            }

        policy_chars = 0
        for r in non_empty_results:
            title = (r.metadata.get("document_title") or "")
            content = (r.content or "").strip()
            if any(k in title for k in ("实施方案", "办法", "招生", "考试科目")):
                policy_chars += len(content)
        if policy_chars < 80:
            return {
                "usable": False,
                "reason": "policy_chars_too_short",
                "policy_chars": policy_chars,
                "non_empty_results": len(non_empty_results),
                "valid_sources": len(valid_sources),
            }

        if not (context or "").strip():
            return {
                "usable": False,
                "reason": "empty_context",
                "policy_chars": policy_chars,
                "non_empty_results": len(non_empty_results),
                "valid_sources": len(valid_sources),
            }

        return {
            "usable": True,
            "reason": "ok",
            "policy_chars": policy_chars,
            "non_empty_results": len(non_empty_results),
            "valid_sources": len(valid_sources),
        }

    def build_context(
        self,
        results: List[RetrievalResult],
        max_length: int = 2000,
        include_metadata: bool = True,
        query: Optional[str] = None,
    ) -> str:
        """
        构建检索结果的上下文文本
        用于插入到 Prompt 中

        Args:
            results: 检索结果
            max_length: 最大长度限制
            include_metadata: 是否包含元数据（文档标题等）
            query: 用户问题（可选；用于日程类片段优先）

        Returns:
            上下文文本
        """
        if not results:
            return "（暂无相关参考文档）"

        results = self._group_and_merge_by_section(results)
        results = apply_rag_prompt_chunk_filters(results, query)

        eff_max_length = min(max_length, RAG_CONTEXT_MAX_LENGTH)

        n = len(results)
        # 多路检索时按条数分配预算；资格/时间类分别向政策正文或日程表倾斜
        header_budget = 120 * n if include_metadata else 40 * n
        usable = max(200, eff_max_length - header_budget - 32)
        if is_eligibility_focus_query(query):
            per_chunk_budgets = _compute_eligibility_content_budgets(results, usable)
        elif is_time_focus_query(query):
            per_chunk_budgets = _compute_time_query_content_budgets(results, usable)
        elif query and is_exam_subjects_focus_query(query):
            per_chunk_budgets = _compute_exam_subject_content_budgets(results, usable)
        else:
            base = max(320, usable // n)
            per_chunk_budgets = [base] * n
        per_chunk_budgets = _rebalance_budgets_by_chunk_type(
            results, per_chunk_budgets, usable, query
        )

        context_parts = []
        current_length = 0

        for i, result in enumerate(results, start=1):
            max_content_per = per_chunk_budgets[i - 1]
            doc_title = result.metadata.get("document_title", "未知文档")
            body = _strip_yaml_frontmatter(result.content or "")
            body = _strip_loose_yaml_lines(body)
            body = _focus_examination_subjects_table_excerpt(
                body, doc_title, query, max_content_per
            )
            body = _cap_exam_subject_table_to_sample_rows(body, doc_title, query)
            body = _focus_eligibility_excerpt(body, doc_title, query, max_content_per)
            body = _focus_schedule_excerpt(body, doc_title, query, max_content_per)
            if len(body) > max_content_per:
                body = body[: max_content_per - 1].rstrip() + "…"

            part_lines = [f"[{i}]"]

            if include_metadata:
                part_lines.append(f"来源：{doc_title}")
                source_url = result.metadata.get("source_url")
                if source_url:
                    part_lines.append(f"链接：{source_url}")
                publish_date = result.metadata.get("publish_date")
                if publish_date:
                    part_lines.append(f"发布日期：{publish_date}")

            part_lines.append(f"内容：{body}")

            part_text = "\n".join(part_lines)

            if current_length + len(part_text) > eff_max_length:
                remaining = eff_max_length - current_length
                if remaining > 80:
                    context_parts.append(part_text[: remaining - 3] + "...")
                break

            context_parts.append(part_text)
            current_length += len(part_text) + 2

        coverage_note = self._detect_subtopic_coverage(results, query)
        if coverage_note:
            context_parts.insert(0, coverage_note)

        return "\n\n".join(context_parts)

    @staticmethod
    def _detect_subtopic_coverage(
        results: List[RetrievalResult], query: Optional[str]
    ) -> Optional[str]:
        """检测资格类专项问题中各免试子主题的覆盖情况，返回简洁标注供模型参考。"""
        if not query:
            return None
        special_keywords = ("退役", "士兵", "免试", "立功", "三等功", "竞赛", "获奖")
        if not any(k in query for k in special_keywords):
            return None

        subtopics = {
            "退役免试": ["退役", "士兵", "军人"],
            "竞赛免试": ["竞赛", "获奖", "技能大赛", "创新大赛", "职业技能大赛"],
            "立功免试": ["三等功", "立功"],
        }
        coverage: Dict[str, bool] = {}
        for name, keywords in subtopics.items():
            covered = False
            for r in results:
                content = (r.content or "").lower()
                if any(kw.lower() in content for kw in keywords):
                    covered = True
                    break
            coverage[name] = covered

        covered_count = sum(1 for c in coverage.values() if c)
        if covered_count == 0 or covered_count == len(subtopics):
            return None

        parts = [f"{name}{'✓' if c else '✗'}" for name, c in coverage.items()]
        return f"[子主题覆盖: {' '.join(parts)}]"

    @staticmethod
    def _find_overlap(a: str, b: str, max_check: int = 50) -> int:
        """返回 a 的后缀与 b 的前缀的重叠长度。"""
        for i in range(min(max_check, len(a), len(b)), 0, -1):
            if a[-i:] == b[:i]:
                return i
        return 0

    def _group_and_merge_by_section(self, results: List[RetrievalResult]) -> List[RetrievalResult]:
        from collections import OrderedDict

        groups: OrderedDict[tuple, List[RetrievalResult]] = OrderedDict()
        for r in results:
            key = (r.metadata.get("document_title", "未知文档"), r.metadata.get("section_title", ""))
            groups.setdefault(key, []).append(r)

        merged = []
        for (doc_title, sec_title), group in groups.items():
            group.sort(key=lambda x: x.metadata.get("paragraph_index", 0))
            if len(group) == 1:
                merged.append(group[0])
                continue
            # 合并内容
            combined = group[0].content
            for nxt in group[1:]:
                overlap = self._find_overlap(combined, nxt.content)
                combined = combined + nxt.content[overlap:]
            # 用第一个 result 的 metadata，但更新内容
            first = group[0]
            merged.append(
                RetrievalResult(
                    chunk_id=first.chunk_id,
                    document_id=first.document_id,
                    content=combined,
                    score=max(r.score for r in group),
                    rank=first.rank,
                    metadata=first.metadata,
                    vector_score=first.vector_score,
                    bm25_score=first.bm25_score,
                )
            )
        return merged

    def build_context_with_sources(
        self,
        results: List[RetrievalResult],
        max_length: int = 2000,
        query: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        构建带完整来源信息的上下文

        Args:
            results: 检索结果
            max_length: 最大长度限制
            query: 用户问题（传入后与 build_context 一致）

        Returns:
            包含 context 和 sources 的字典
        """
        ordered = apply_rag_prompt_chunk_filters(list(results), query)
        context = self.build_context(ordered, max_length, include_metadata=True, query=query)

        # 构建来源列表（与 [1][2]… 顺序一致）
        sources = []
        for result in ordered:
            source = {
                'chunk_id': result.chunk_id,
                'document_id': result.document_id,
                'title': result.metadata.get('document_title', '未知文档'),
                'snippet': result.content[:200] + '...' if len(result.content) > 200 else result.content,
                'relevance_score': round(result.score, 3),
                'rank': result.rank
            }
            source_url = result.metadata.get("source_url")
            if source_url:
                source["source_url"] = source_url
            publish_date = result.metadata.get("publish_date")
            if publish_date:
                source["publish_date"] = publish_date

            sources.append(source)

        return {
            'context': context,
            'sources': sources
        }

    async def index_file(
        self,
        file_path: str,
        metadata: Optional[Dict[str, Any]] = None,
        progress: Optional[IndexingProgressFn] = None,
    ):
        """
        索引文件（代理方法）

        Args:
            file_path: 文件路径
            metadata: 元数据
            progress: 可选索引进度回调

        Returns:
            文档对象
        """
        return await self.indexing.index_file(file_path, metadata, progress=progress)

    async def index_text(
        self,
        text: str,
        title: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        progress: Optional[IndexingProgressFn] = None,
    ):
        """
        索引文本（代理方法）

        Args:
            text: 文本内容
            title: 标题
            metadata: 元数据
            progress: 可选索引进度回调

        Returns:
            文档对象
        """
        return await self.indexing.index_text(text, title, metadata, progress=progress)

    async def delete_document(self, document_id: str) -> bool:
        """
        删除文档（代理方法）

        Args:
            document_id: 文档ID

        Returns:
            是否删除成功
        """
        return await self.indexing.delete_document(document_id)

    async def get_stats(self) -> Dict[str, Any]:
        """
        获取知识库统计信息

        Returns:
            统计信息字典
        """
        try:
            return await get_vector_store_stats(self._retrieval)
        except Exception as e:
            return {
                'vector_count': 0,
                'health_status': f'error: {str(e)}',
                'score_threshold': 0.0
            }

    async def reset_vector_store(self) -> None:
        """重建空向量集合。"""
        await reset_vector_store(self._retrieval)
