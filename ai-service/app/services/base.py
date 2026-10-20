"""
Service abstractions — the ONLY thing the API layer depends on.

Rules:
    - API layer imports ONLY from this file (AgentService, BaseEmbeddingService).
    - Concrete implementations live in services/agents/ and services/embedding.py.
    - DI layer (core/dependencies.py) wires concrete → abstraction.

SOLID compliance:
    - S: Each ABC defines a single responsibility.
    - O: New agents extend AgentService — no existing code changes.
    - L: Any AgentService subclass is substitutable via DI.
    - I: invoke() and stream() are the minimal interface.
    - D: API layer depends on abstractions, not concretions.
"""

from abc import ABC, abstractmethod
from typing import Any, AsyncIterator

from app.config import Settings


class AgentService(ABC):
    """
    Abstract base for all AI agents.

    Every agent (chatbot, RAG, multi-agent, ...) MUST implement:
        - invoke()  → full response
        - stream()  → token-by-token (SSE-ready)

    API layer calls ONLY these 2 methods — it never knows
    what framework or model runs inside.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @abstractmethod
    async def invoke(self, message: str, **kwargs: Any) -> dict:
        """
        Process a message and return the complete result.

        Returns:
            dict with keys: answer (str), model (str),
                            usage (dict | None), latency_ms (float)
        """
        ...

    @abstractmethod
    async def stream(self, message: str, **kwargs: Any) -> AsyncIterator[str]:
        """
        Process a message and yield tokens one-by-one.

        Yields:
            str — individual text tokens / chunks
        """
        ...
        # Trick: must have a yield in body for AsyncIterator type hint
        yield  # pragma: no cover


class BaseEmbeddingService(ABC):
    """
    Abstract base for embedding services.

    Concrete: OpenAIEmbeddingService, OllamaEmbeddingService, etc.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @abstractmethod
    async def embed(self, text: str | list[str], **kwargs: Any) -> dict:
        """
        Create embeddings for one or more texts.

        Returns:
            dict with keys: embedding (list[list[float]]), model (str),
                            dimensions (int), usage (dict | None),
                            latency_ms (float)
        """
        ...
