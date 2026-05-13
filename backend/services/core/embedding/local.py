"""
本地 Embedding 实现
使用 Sentence-Transformers 加载本地模型（如 BGE）进行文本向量化
支持离线模式，避免每次启动都访问 HuggingFace
"""

import asyncio
from typing import List

from services.core.embedding.provider import EmbeddingProvider


class LocalEmbedding(EmbeddingProvider):
    """
    本地模型 Embedding 实现
    使用 sentence-transformers 加载本地模型
    """

    # 模型维度映射
    MODEL_DIMENSIONS = {
        "BAAI/bge-large-zh-v1.5": 1024,
        "BAAI/bge-base-zh-v1.5": 768,
        "BAAI/bge-small-zh-v1.5": 512,
        "BAAI/bge-m3": 1024,  # 支持多语言的模型
    }

    def __init__(
        self,
        model_name: str = "BAAI/bge-large-zh-v1.5",
        device: str = None,
        normalize_embeddings: bool = True,
        local_files_only: bool = True,
    ):
        """
        初始化本地 Embedding 模型

        Args:
            model_name: 模型名称或路径
            device: 计算设备（'cuda', 'cpu', 或 None 自动选择）
            normalize_embeddings: 是否归一化向量
            local_files_only: 是否仅使用本地模型（不联网），默认为 True
        """
        self.model_name = model_name
        self.device = device
        self.normalize_embeddings = normalize_embeddings
        self.local_files_only = local_files_only

        # 确定向量维度
        dimension = self.MODEL_DIMENSIONS.get(model_name, 768)
        super().__init__(dimension)

        # 延迟加载模型
        self._model = None

    def _load_model(self):
        """延迟加载模型（支持离线模式）"""
        if self._model is not None:
            return

        try:
            from sentence_transformers import SentenceTransformer

            mode_str = "离线模式" if self.local_files_only else "在线模式"
            print(f"[LocalEmbedding] 正在加载模型 [{mode_str}]: {self.model_name}")

            # 关键修复：local_files_only=True 避免联网
            self._model = SentenceTransformer(
                self.model_name, device=self.device, local_files_only=self.local_files_only
            )
            print(f"[LocalEmbedding] 模型加载完成，维度: {self.dimension}")

        except ImportError:
            raise ImportError(
                "请先安装 sentence-transformers: pip install sentence-transformers>=2.2.0"
            )

    @property
    def max_batch_size(self) -> int:
        """最大批处理大小"""
        # 根据可用内存调整，本地模型可以适当增大
        return 64

    async def embed(self, texts: List[str]) -> List[List[float]]:
        """
        批量文本向量化

        Args:
            texts: 待向量化的文本列表

        Returns:
            向量列表
        """
        if not texts:
            return []

        # 确保模型已加载
        self._load_model()

        try:
            # 使用线程池执行同步推理
            loop = asyncio.get_running_loop()

            embeddings = await loop.run_in_executor(
                None,
                lambda: self._model.encode(
                    texts, normalize_embeddings=self.normalize_embeddings, show_progress_bar=False
                ).tolist(),
            )

            return embeddings

        except Exception as e:
            print(f"[Error] 本地 Embedding 失败: {str(e)}")
            raise

    def embed_sync(self, texts: List[str]) -> List[List[float]]:
        """
        同步版本的 embed（用于非异步上下文）

        Args:
            texts: 待向量化的文本列表

        Returns:
            向量列表
        """
        if not texts:
            return []

        self._load_model()

        embeddings = self._model.encode(
            texts, normalize_embeddings=self.normalize_embeddings, show_progress_bar=False
        ).tolist()

        return embeddings
