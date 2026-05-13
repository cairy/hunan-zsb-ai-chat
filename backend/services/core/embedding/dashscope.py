"""
百炼 / DashScope 文本嵌入（OpenAI 兼容 Embeddings API）
见：https://help.aliyun.com/zh/model-studio/embedding-interfaces-compatible-with-openai
``text-embedding-v4`` 单次请求最大 10 条，须分批。
"""

from typing import List

from openai import AsyncOpenAI

from services.core.embedding.provider import EmbeddingProvider


class DashScopeEmbedding(EmbeddingProvider):
    """通过 ``AsyncOpenAI`` 访问 ``/compatible-mode/v1`` 的 ``/embeddings`` 接口。"""

    DASHSCOPE_V4_MAX_BATCH = 10

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        dimension: int,
        timeout: float = 60.0,
    ):
        if not api_key:
            raise ValueError("DashScope 嵌入需要 EMBEDDING_API_KEY")
        if dimension < 1:
            raise ValueError("EMBEDDING_DIMENSIONS 须为大于 0 的整数")
        super().__init__(dimension)
        self._model = model
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url.rstrip("/"),
            timeout=timeout,
        )

    @property
    def max_batch_size(self) -> int:
        return self.DASHSCOPE_V4_MAX_BATCH

    async def embed(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        out: List[List[float]] = []
        for batch in self.split_batch(texts):
            resp = await self._call_embeddings(batch)
            by_index = {item.index: list(item.embedding) for item in resp.data}
            for j in range(len(batch)):
                out.append(by_index[j])
        return out

    async def _call_embeddings(self, batch: List[str]):
        try:
            return await self._client.embeddings.create(
                model=self._model,
                input=batch,
                dimensions=self.dimension,
                encoding_format="float",
            )
        except TypeError:
            return await self._client.embeddings.create(
                model=self._model,
                input=batch,
                extra_body={
                    "dimensions": self.dimension,
                    "encoding_format": "float",
                },
            )
