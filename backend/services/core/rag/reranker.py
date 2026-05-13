"""
重排序服务
提供基于Cross-Encoder的语义重排序功能
"""

import logging
import re
from typing import List, Optional, Dict, Any
from dataclasses import dataclass

from services.infra.vector.base import SearchResult

logger = logging.getLogger(__name__)


@dataclass
class RerankedResult:
    """重排序后的结果"""

    chunk_id: str
    document_id: str
    content: str
    original_score: float  # 原始分数
    rerank_score: float  # 重排序分数
    metadata: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "content": self.content,
            "original_score": self.original_score,
            "rerank_score": self.rerank_score,
            "metadata": self.metadata,
        }


class CrossEncoderReranker:
    """
    基于Cross-Encoder的语义重排序器
    使用轻量级本地模型进行精确的query-doc相关性评分
    """

    def __init__(
        self,
        model_name: str = "BAAI/bge-reranker-base",
        device: str = None,
        max_length: int = 512,
        batch_size: int = 8,
    ):
        """
        初始化Cross-Encoder重排序器

        Args:
            model_name: 模型名称（默认BAAI/bge-reranker-base）
            device: 计算设备（None表示自动选择）
            max_length: 最大序列长度
            batch_size: 批处理大小
        """
        self.model_name = model_name
        self.device = device or ("cuda" if self._check_cuda() else "cpu")
        self.max_length = max_length
        self.batch_size = batch_size

        self._model = None
        self._tokenizer = None
        self._initialized = False

    def _check_cuda(self) -> bool:
        """检查CUDA是否可用"""
        try:
            import torch

            return torch.cuda.is_available()
        except ImportError:
            return False

    def _init_model(self):
        """延迟初始化模型"""
        if self._initialized:
            return

        try:
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            logger.info("加载Cross-Encoder模型: %s", self.model_name)

            self._tokenizer = AutoTokenizer.from_pretrained(self.model_name, local_files_only=False)
            self._model = AutoModelForSequenceClassification.from_pretrained(
                self.model_name, local_files_only=False
            )
            self._model.to(self.device)
            self._model.eval()

            self._initialized = True
            logger.info("Cross-Encoder模型加载完成，使用设备: %s", self.device)

        except ImportError:
            logger.warning("transformers或torch未安装，Cross-Encoder重排序将不可用")
            logger.info("安装命令: pip install transformers torch")
            raise
        except Exception as e:
            logger.error("Cross-Encoder模型加载失败: %s", e)
            raise

    async def rerank(
        self, query: str, results: List[SearchResult], top_k: Optional[int] = None
    ) -> List[RerankedResult]:
        """
        对检索结果进行重排序

        Args:
            query: 查询文本
            results: 待重排序的检索结果
            top_k: 返回前K个结果（None表示全部返回）

        Returns:
            重排序后的结果列表
        """
        if not results:
            return []

        # 尝试初始化模型
        try:
            self._init_model()
        except Exception as e:
            logger.warning("Cross-Encoder初始化失败，使用备用重排序: %s", e)
            return self._fallback_rerank(query, results)

        try:
            import asyncio

            # 准备输入对
            pairs = []
            for r in results:
                # 截断长文本
                content = r.content[: self.max_length * 2]  # 粗略截断，tokenizer会进一步处理
                pairs.append([query, content])

            # 分批处理
            scores = []
            loop = asyncio.get_running_loop()

            for i in range(0, len(pairs), self.batch_size):
                batch = pairs[i : i + self.batch_size]

                # 在线程池中执行模型推理
                batch_scores = await loop.run_in_executor(None, self._compute_scores, batch)
                scores.extend(batch_scores)

            # 构建重排序结果
            reranked = []
            for i, (result, score) in enumerate(zip(results, scores)):
                reranked.append(
                    RerankedResult(
                        chunk_id=result.chunk_id,
                        document_id=result.document_id,
                        content=result.content,
                        original_score=result.score,
                        rerank_score=float(score),
                        metadata=result.metadata,
                    )
                )

            # 按重排序分数降序排列
            reranked.sort(key=lambda x: x.rerank_score, reverse=True)

            # 返回前K个
            if top_k:
                reranked = reranked[:top_k]

            return reranked

        except Exception as e:
            logger.error("Cross-Encoder重排序失败: %s", e)
            return self._fallback_rerank(query, results)

    def _compute_scores(self, pairs: List[List[str]]) -> List[float]:
        """
        计算Cross-Encoder分数（同步方法，在线程池中执行）

        Args:
            pairs: [[query, doc], ...]

        Returns:
            分数列表
        """
        import torch

        with torch.no_grad():
            # Tokenize
            inputs = self._tokenizer(
                pairs,
                padding=True,
                truncation=True,
                max_length=self.max_length,
                return_tensors="pt",
            )

            # 移动到设备
            inputs = {k: v.to(self.device) for k, v in inputs.items()}

            # 前向传播
            outputs = self._model(**inputs)
            scores = outputs.logits.squeeze(-1)

            # 转换为概率（如果模型输出是logits）
            if scores.dim() == 1:
                scores = torch.sigmoid(scores)

            return scores.cpu().numpy().tolist()

    def _fallback_rerank(self, query: str, results: List[SearchResult]) -> List[RerankedResult]:
        """
        备用重排序方法（基于关键词匹配）

        Args:
            query: 查询文本
            results: 待重排序的结果

        Returns:
            重排序后的结果
        """
        # 提取查询关键词
        query_terms = set(self._extract_keywords(query))

        reranked = []
        for result in results:
            # 计算关键词匹配分数
            content_terms = set(self._extract_keywords(result.content))

            # Jaccard相似度
            intersection = len(query_terms & content_terms)
            union = len(query_terms | content_terms)
            jaccard = intersection / union if union > 0 else 0

            # 额外奖励：标题匹配
            title_bonus = 0
            doc_title = result.metadata.get("document_title", "")
            for term in query_terms:
                if term in doc_title.lower():
                    title_bonus += 0.1

            # 组合分数
            combined_score = 0.4 * result.score + 0.4 * jaccard + 0.2 * min(title_bonus, 0.5)

            reranked.append(
                RerankedResult(
                    chunk_id=result.chunk_id,
                    document_id=result.document_id,
                    content=result.content,
                    original_score=result.score,
                    rerank_score=combined_score,
                    metadata=result.metadata,
                )
            )

        # 排序
        reranked.sort(key=lambda x: x.rerank_score, reverse=True)
        return reranked

    def _extract_keywords(self, text: str) -> List[str]:
        """提取关键词（中文词组和英文单词）"""
        # 提取中文词组（2-6个字符）
        chinese_words = re.findall(r"[一-龥]{2,6}", text.lower())
        # 提取英文单词
        english_words = re.findall(r"[a-zA-Z]+", text.lower())
        return chinese_words + english_words


class SimpleReranker:
    """
    简单重排序器（不依赖深度学习模型）
    基于关键词匹配和TF-IDF思想
    """

    def __init__(self):
        """初始化简单重排序器"""
        pass

    async def rerank(
        self, query: str, results: List[SearchResult], top_k: Optional[int] = None
    ) -> List[RerankedResult]:
        """
        对检索结果进行重排序

        Args:
            query: 查询文本
            results: 待重排序的检索结果
            top_k: 返回前K个结果

        Returns:
            重排序后的结果列表
        """
        if not results:
            return []

        # 分词
        query_terms = self._tokenize(query)
        query_term_counts = self._count_terms(query_terms)

        reranked = []
        for result in results:
            content_terms = self._tokenize(result.content)
            content_term_counts = self._count_terms(content_terms)

            # 计算TF-IDF风格的分数
            score = 0.0
            doc_length = len(content_terms) if content_terms else 1

            for term, query_freq in query_term_counts.items():
                if term in content_term_counts:
                    # TF（词频）
                    tf = content_term_counts[term] / doc_length
                    # IDF（简化为常数，因为我们只有query作为参考）
                    idf = 1.0
                    score += tf * idf

            # 额外奖励
            # 1. 标题匹配奖励
            title_bonus = 0
            doc_title = result.metadata.get("document_title", "")
            for term in query_term_counts.keys():
                if term in doc_title.lower():
                    title_bonus += 0.15

            # 2. 精确短语匹配奖励
            phrase_bonus = 0
            if query.lower() in result.content.lower():
                phrase_bonus = 0.2

            # 章节标题匹配奖励
            section_bonus = 0.0
            sec_title = result.metadata.get("section_title", "")
            for term in query_term_counts.keys():
                if term in sec_title.lower():
                    section_bonus += 0.15

            # 附件匹配奖励
            attachment_bonus = 0.0
            att_match = re.search(r"附件\s*(\d+)", query)
            if att_match:
                att_num = att_match.group(1)
                doc_title = result.metadata.get("document_title", "")
                if f"附件{att_num}" in doc_title or f"附件 {att_num}" in doc_title:
                    attachment_bonus = 0.20

            # 关键词密度惩罚
            penalty = 1.0
            if len(result.content) > 800:
                keyword_chars = sum(
                    len(t) * c for t, c in content_term_counts.items() if t in query_term_counts
                )
                density = keyword_chars / len(result.content) if result.content else 0
                if density < 0.01:
                    penalty = 0.90

            # 组合分数（原始向量分数 + 关键词分数 + 各种奖励）
            # 归一化原始分数到0-1
            normalized_original = min(1.0, result.score)

            combined_score = (
                0.5 * normalized_original
                + 0.3 * min(1.0, score * 5)  # 放大关键词分数
                + 0.1 * min(0.5, title_bonus)
                + 0.1 * phrase_bonus
                + min(0.15, section_bonus)
                + min(0.20, attachment_bonus)
            ) * penalty

            reranked.append(
                RerankedResult(
                    chunk_id=result.chunk_id,
                    document_id=result.document_id,
                    content=result.content,
                    original_score=result.score,
                    rerank_score=combined_score,
                    metadata=result.metadata,
                )
            )

        # 按重排序分数降序排列
        reranked.sort(key=lambda x: x.rerank_score, reverse=True)

        if top_k:
            reranked = reranked[:top_k]

        return reranked

    def _tokenize(self, text: str) -> List[str]:
        """分词：提取中文词组（含2字子串）与英文单词。"""
        text_lower = text.lower()
        # 提取中文词组（2-6个字符）
        chinese_words = re.findall(r"[一-龥]{2,6}", text_lower)
        # 对长度≥3的词组额外拆出2字子串，增加短词命中（如"报名"在"网上报名时间"中）
        bigrams: List[str] = []
        for w in chinese_words:
            if len(w) >= 3:
                for i in range(len(w) - 1):
                    bigrams.append(w[i : i + 2])
        # 提取英文单词
        english_words = re.findall(r"[a-zA-Z]+", text_lower)
        return chinese_words + bigrams + english_words

    def _count_terms(self, terms: List[str]) -> Dict[str, int]:
        """统计词频"""
        counts: Dict[str, int] = {}
        for term in terms:
            counts[term] = counts.get(term, 0) + 1
        return counts
