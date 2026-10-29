"""
Embedding service — concrete implementations of BaseEmbeddingService.

Supports:
    - Ollama embeddings (nomic-embed-text)

Embeddings run locally through Ollama, so no external API key is required.
Google GenAI embeddings have been removed from this service.
"""

import logging
import time
from typing import Any

from app.config import Settings
from app.services.base import BaseEmbeddingService

logger = logging.getLogger(__name__)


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
        """Create embeddings using Ollama."""
        input_texts = text if isinstance(text, list) else [text]
        start = time.perf_counter()

        try:
            vectors = await self.embeddings.aembed_documents(input_texts)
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
            latency_ms = (time.perf_counter() - start) * 1000
            logger.error(
                "Embedding failed",
                extra={
                    "model": self.model_name,
                    "latency_ms": f"{latency_ms:.1f}",
                    "error": str(exc),
                },
            )
            raise
