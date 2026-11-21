"""
FastAPI application entry point.

Run with:
    uvicorn app.main:app --reload

Swagger UI:
    http://localhost:8000/docs
"""

import logging
from asyncio import TimeoutError as AsyncTimeoutError
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.config import get_settings
from app.core.database import init_pgvector_and_tables
from app.core.dependencies import get_document_catalog_cache, get_embedding_service
from app.core.exceptions import (
    EmbeddingProviderError,
    LLMProviderError,
    embedding_provider_error_handler,
    general_exception_handler,
    llm_provider_error_handler,
    timeout_handler,
)
from app.core.middleware import RequestLoggingMiddleware
from app.services.agents.llm_factory import warmup_llm
from app.utils.logger import setup_logging

logger = logging.getLogger(__name__)

# ── Lifespan (startup / shutdown) ────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Run once on startup, yield, then run on shutdown."""
    settings = get_settings()
    setup_logging(settings.log_level)
    app.state.debug = settings.debug
    await init_pgvector_and_tables()

    catalog_cache = get_document_catalog_cache()
    await catalog_cache.synchronize_from_backend(settings)

    # Pre-warming LLM and Embedding service
    warmup_llm(settings)
    embedding_svc = None
    try:
        embedding_svc = get_embedding_service()
        if hasattr(embedding_svc, "get_client"):
            embedding_svc.get_client()
    except Exception as exc:
        logger.warning(
            "Failed to pre-warm embedding service", extra={"error": str(exc)}
        )

    yield

    # Cleanup resources on shutdown
    if embedding_svc is not None and hasattr(embedding_svc, "close"):
        try:
            await embedding_svc.close()
        except Exception as exc:
            logger.warning(
                "Error closing embedding service client",
                extra={"error": str(exc)},
            )


# ── App ──────────────────────────────────────────────────────────────────

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "AI Service API — Production-ready LLM interface.\n\n"
        "Endpoints:\n"
        "- **GET /health** — Service status\n"
        "- **POST /chat** — Chat (full response)\n"
        "- **POST /chat/stream** — Chat (streaming SSE)\n"
        "- **POST /embedding** — Text embeddings for RAG\n"
    ),
    lifespan=lifespan,
)


# ── Middleware ───────────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Hackathon: allow all. Production: restrict.
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Server-Timing", "X-Request-ID"],
)
app.add_middleware(RequestLoggingMiddleware)


# ── Exception Handlers ──────────────────────────────────────────────────

app.add_exception_handler(AsyncTimeoutError, timeout_handler)
app.add_exception_handler(LLMProviderError, llm_provider_error_handler)
app.add_exception_handler(EmbeddingProviderError, embedding_provider_error_handler)
app.add_exception_handler(Exception, general_exception_handler)

# ── Routes ───────────────────────────────────────────────────────────────

app.include_router(api_router)
