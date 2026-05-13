"""
进程内 BM25 倒排索引，供 Chroma / Milvus 本地混合检索共用（与数据库存储解耦）。
"""

import math
import re
from collections import Counter, defaultdict
from typing import Dict, List


class BM25Index:
    """
    简化版BM25索引实现
    用于混合检索中的关键词匹配
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        """
        初始化BM25索引

        Args:
            k1: 控制词频饱和度的参数（默认1.5）
            b: 控制文档长度归一化的参数（默认0.75）
        """
        self.k1 = k1
        self.b = b

        # 索引数据结构
        self.documents: Dict[str, str] = {}
        self.term_freq: Dict[str, Dict[str, int]] = {}
        self.doc_freq: Dict[str, int] = {}
        self.doc_lengths: Dict[str, int] = {}
        self.avg_doc_length: float = 0.0
        self.total_docs: int = 0
        self.chunk_id_to_doc_id: Dict[str, str] = {}

    def _tokenize(self, text: str) -> List[str]:
        """分词：提取中文词组和英文单词"""
        chinese_words = re.findall(r"[一-龥]{2,6}", text.lower())
        english_words = re.findall(r"[a-zA-Z]+", text.lower())
        return chinese_words + english_words

    def add_document(self, doc_id: str, content: str, chunk_id: str = None):
        """添加文档到索引"""
        self.documents[doc_id] = content
        if chunk_id:
            self.chunk_id_to_doc_id[chunk_id] = doc_id

        token_counts = Counter(self._tokenize(content))
        self.doc_lengths[doc_id] = sum(token_counts.values())

        for term, freq in token_counts.items():
            if term not in self.term_freq:
                self.term_freq[term] = {}
            self.term_freq[term][doc_id] = freq

        for term in token_counts.keys():
            self.doc_freq[term] = self.doc_freq.get(term, 0) + 1

        self.total_docs = len(self.documents)
        if self.total_docs > 0:
            self.avg_doc_length = sum(self.doc_lengths.values()) / self.total_docs

    def remove_document(self, doc_id: str):
        """从索引中移除文档"""
        if doc_id not in self.documents:
            return

        content = self.documents[doc_id]
        unique_terms = set(self._tokenize(content))

        for term in unique_terms:
            if term in self.term_freq and doc_id in self.term_freq[term]:
                del self.term_freq[term][doc_id]
                if not self.term_freq[term]:
                    del self.term_freq[term]
                self.doc_freq[term] = self.doc_freq.get(term, 0) - 1
                if self.doc_freq[term] <= 0:
                    del self.doc_freq[term]

        del self.documents[doc_id]
        del self.doc_lengths[doc_id]

        chunks_to_remove = [cid for cid, did in self.chunk_id_to_doc_id.items() if did == doc_id]
        for cid in chunks_to_remove:
            del self.chunk_id_to_doc_id[cid]

        self.total_docs = len(self.documents)
        if self.total_docs > 0:
            self.avg_doc_length = sum(self.doc_lengths.values()) / self.total_docs
        else:
            self.avg_doc_length = 0.0

    def search(self, query: str, top_k: int = 5) -> List[tuple]:
        """
        BM25检索

        Returns:
            List[(doc_id, score)] 按分数降序排列
        """
        if not self.documents:
            return []

        query_terms = self._tokenize(query)
        if not query_terms:
            return []

        scores = defaultdict(float)

        for term in query_terms:
            if term not in self.term_freq:
                continue

            df = self.doc_freq.get(term, 0)
            if df == 0:
                continue
            idf = math.log((self.total_docs - df + 0.5) / (df + 0.5) + 1)

            for d_id, freq in self.term_freq[term].items():
                doc_length = self.doc_lengths.get(d_id, 0)
                avg_length = self.avg_doc_length if self.avg_doc_length > 0 else 1

                tf_component = freq * (self.k1 + 1)
                denom = freq + self.k1 * (1 - self.b + self.b * doc_length / avg_length)
                score = idf * tf_component / denom if denom > 0 else 0

                scores[d_id] += score

        sorted_scores = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        return sorted_scores[:top_k]

    def clear(self) -> None:
        """清空索引"""
        self.documents.clear()
        self.term_freq.clear()
        self.doc_freq.clear()
        self.doc_lengths.clear()
        self.chunk_id_to_doc_id.clear()
        self.avg_doc_length = 0.0
        self.total_docs = 0
