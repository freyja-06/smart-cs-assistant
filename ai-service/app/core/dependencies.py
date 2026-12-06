"""
Dependency Injection — the ONLY place that decides which concrete class to use.
"""

from functools import lru_cache

from app.config import get_settings
from app.core.database import AsyncSessionLocal
from app.services.base import AgentService, BaseEmbeddingService
from app.services.document_catalog import DocumentCatalogCache


@lru_cache
def get_document_catalog_cache() -> DocumentCatalogCache:
    settings = get_settings()
    return DocumentCatalogCache(settings.document_catalog_freshness_ttl_seconds)


@lru_cache
def get_agent_service() -> AgentService:
    """Singleton agent service backed by the deterministic pipeline."""
    from app.services.orchestration.query_pipeline import DeterministicAgentService

    return DeterministicAgentService(
        get_settings(),
        catalog_cache=get_document_catalog_cache(),
        embedding_service=get_embedding_service(),
        session_factory=AsyncSessionLocal,
    )


@lru_cache
def get_embedding_service() -> BaseEmbeddingService:
    """Chọn Embedding Service theo settings.embedding_provider."""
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
