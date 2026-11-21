"""
Dependency Injection — the ONLY place that decides which concrete class to use.

When adding a new agent:
    1. Create a class inheriting AgentService in services/agents/
    2. Change get_agent_service() below → return YourNewAgent(get_settings())
    3. DONE. No other file is affected.

Embeddings always use the local Ollama service (no external API key).

This is the single point of change for the entire service.
"""

from functools import lru_cache

from app.config import get_settings
from app.services.base import AgentService, BaseEmbeddingService
from app.services.document_catalog import DocumentCatalogCache


@lru_cache
def get_document_catalog_cache() -> DocumentCatalogCache:
    settings = get_settings()
    return DocumentCatalogCache(settings.document_catalog_freshness_ttl_seconds)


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
    """Chọn Embedding Service theo settings.embedding_provider (ollama | shopaikey | local)."""
    settings = get_settings()
    provider = settings.embedding_provider

    if provider == "ollama":
        from app.services.embedding import OllamaEmbeddingService

        return OllamaEmbeddingService(settings)
    if provider == "shopaikey":
        from app.services.embedding import ShopaikeyEmbeddingService

        return ShopaikeyEmbeddingService(settings)
    if provider == "local":
        from app.services.embedding import DeterministicLocalEmbeddingService

        return DeterministicLocalEmbeddingService(settings)

    raise ValueError(f"Unknown EMBEDDING_PROVIDER: {provider}")
