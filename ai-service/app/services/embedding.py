import hashlib
import logging
import math
import time
from typing import Any

import httpx
from app.config import FIXED_EMBEDDING_DIMENSION, Settings
from app.services.base import BaseEmbeddingService

logger = logging.getLogger(__name__)

EMBEDDING_DIMENSION = FIXED_EMBEDDING_DIMENSION


def _validate_dimensions(
    vectors: list[list[float]], expected_dim: int = EMBEDDING_DIMENSION
) -> None:
    for idx, vec in enumerate(vectors):
        if len(vec) != expected_dim:
            raise ValueError(
                f"Vector tại vị trí {idx} có {len(vec)} chiều, "
                f"không khớp {expected_dim} chiều yêu cầu của document_chunks."
            )


class OllamaEmbeddingService(BaseEmbeddingService):
    """Ollama embedding service (local, free)."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        from langchain_ollama import OllamaEmbeddings

        self.embeddings = OllamaEmbeddings(
            base_url=settings.ollama_base_url,
            model=settings.ollama_embedding_model,
        )
        self.model_name = settings.ollama_embedding_model

    async def embed(self, text: str | list[str], **kwargs: Any) -> dict:
        input_texts = text if isinstance(text, list) else [text]
        start = time.perf_counter()
        try:
            vectors = await self.embeddings.aembed_documents(input_texts)
            _validate_dimensions(vectors)  # đảm bảo đúng 768 chiều
            latency_ms = (time.perf_counter() - start) * 1000
            logger.info(
                "Embedding completed",
                extra={
                    "model": self.model_name,
                    "input_count": len(input_texts),
                    "latency_ms": f"{latency_ms:.1f}",
                },
            )
            return {
                "embedding": vectors,
                "model": self.model_name,
                "dimensions": len(vectors[0]) if vectors else 0,
                "usage": None,
                "latency_ms": round(latency_ms, 1),
            }
        except Exception as exc:
            logger.error(
                "Embedding failed",
                extra={"model": self.model_name, "error": str(exc)},
            )
            raise


class ShopaikeyEmbeddingService(BaseEmbeddingService):
    """OpenAI-compatible embedding with credentials independent from the LLM.

    Reads EMBEDDING_API_KEY / EMBEDDING_BASE_URL. Missing values fall back to
    OTHER_API_KEY / OTHER_BASE_URL so existing deployments keep working.
    """

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        api_key = settings.embedding_api_key.strip()
        base_url = settings.embedding_base_url.strip()
        missing: list[str] = []
        if not api_key:
            api_key = settings.other_api_key.strip()
            missing.append("EMBEDDING_API_KEY")
        if not base_url:
            base_url = settings.other_base_url.strip()
            missing.append("EMBEDDING_BASE_URL")
        if missing:
            logger.warning(
                "Embedding credentials not set; falling back to OTHER_* variables",
                extra={"missing": missing},
            )
        if not api_key:
            raise ValueError(
                "EMBEDDING_API_KEY is required when EMBEDDING_PROVIDER=shopaikey "
                "(or set OTHER_API_KEY as a fallback)."
            )
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model_name = settings.shopaikey_embedding_model
        self._client: httpx.AsyncClient | None = None

    def get_client(self) -> httpx.AsyncClient:
        """Trả về persistent httpx.AsyncClient tái sử dụng connection pool."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    async def close(self) -> None:
        """Đóng client connection pool khi shutdown."""
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def embed(self, text: str | list[str], **kwargs: Any) -> dict:
        input_texts = text if isinstance(text, list) else [text]
        start = time.perf_counter()
        client = self.get_client()
        payload: dict = {"input": input_texts, "model": self.model_name}
        if "text-embedding-3" in self.model_name:
            payload["dimensions"] = EMBEDDING_DIMENSION
        resp = await client.post(
            f"{self.base_url}/embeddings",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()["data"]
        vectors = [item["embedding"][:EMBEDDING_DIMENSION] for item in data]
        _validate_dimensions(vectors)
        latency_ms = (time.perf_counter() - start) * 1000
        return {
            "embedding": vectors,
            "model": self.model_name,
            "dimensions": EMBEDDING_DIMENSION,
            "usage": None,
            "latency_ms": round(latency_ms, 1),
        }


class DeterministicLocalEmbeddingService(BaseEmbeddingService):
    """Vector giả lập (hash SHA-256, chuẩn hóa L2).

    Chỉ dùng cho test/CI khi chưa có Ollama/API key.
    """

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.model_name = "deterministic-local"

    async def embed(self, text: str | list[str], **kwargs: Any) -> dict:
        input_texts = text if isinstance(text, list) else [text]
        start = time.perf_counter()
        vectors: list[list[float]] = []
        for t in input_texts:
            raw: list[float] = []
            counter = 0
            while len(raw) < EMBEDDING_DIMENSION:
                digest = hashlib.sha256(f"{t}::{counter}".encode("utf-8")).digest()
                for b in digest:
                    if len(raw) < EMBEDDING_DIMENSION:
                        raw.append((b / 127.5) - 1.0)
                counter += 1
            norm = math.sqrt(sum(x * x for x in raw)) or 1.0
            vectors.append([x / norm for x in raw])
        _validate_dimensions(vectors)
        latency_ms = (time.perf_counter() - start) * 1000
        return {
            "embedding": vectors,
            "model": self.model_name,
            "dimensions": EMBEDDING_DIMENSION,
            "usage": None,
            "latency_ms": round(latency_ms, 1),
        }
