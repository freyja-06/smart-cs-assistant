"""
Dependency Injection — the ONLY place that decides which concrete class to use.

When adding a new agent:
    1. Create a class inheriting AgentService in services/agents/
    2. Change get_agent_service() below → return YourNewAgent(get_settings())
    3. DONE. No other file is affected.

When swapping embedding provider:
    1. Change EMBEDDING_PROVIDER in .env (or get_embedding_service below)
    2. DONE.

This is the single point of change for the entire service.
"""

from functools import lru_cache

from app.config import get_settings
from app.services.base import AgentService, BaseEmbeddingService


@lru_cache
def get_agent_service() -> AgentService:
    """
    Singleton agent service.

    The LLM provider is determined by LLM_PROVIDER in .env
    (handled inside HAgentService via _create_llm factory).
    """
    from app.services.agents.h_agent import HAgentService

    return HAgentService(get_settings())


@lru_cache
def get_embedding_service() -> BaseEmbeddingService:
    """
    Singleton embedding service.

    Provider is determined by EMBEDDING_PROVIDER in .env.
    """
    settings = get_settings()

    if settings.embedding_provider == "ollama":
        from app.services.embedding import OllamaEmbeddingService

        return OllamaEmbeddingService(settings)

    else:  # google (default)
        from app.services.embedding import GoogleEmbeddingService

        return GoogleEmbeddingService(settings)
