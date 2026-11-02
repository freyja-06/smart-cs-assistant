"""
FastAPI application entry point.

Run with:
    uvicorn app.main:app --reload

Swagger UI:
    http://localhost:8000/docs
"""

from asyncio import TimeoutError as AsyncTimeoutError
from contextlib import asynccontextmanager

from app.api.router import api_router
from app.config import get_settings
from app.core.database import init_pgvector_and_tables
from app.core.exceptions import (
    EmbeddingProviderError,
    embedding_provider_error_handler,
    general_exception_handler,
    timeout_handler,
)
from app.core.middleware import RequestLoggingMiddleware
from app.utils.logger import setup_logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# ── Lifespan (startup / shutdown) ────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Run once on startup, yield, then run on shutdown."""
    settings = get_settings()
    setup_logging(settings.log_level)
    app.state.debug = settings.debug
    await init_pgvector_and_tables()
    yield
    # Cleanup resources here if needed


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
)
app.add_middleware(RequestLoggingMiddleware)


# ── Exception Handlers ──────────────────────────────────────────────────

app.add_exception_handler(AsyncTimeoutError, timeout_handler)
app.add_exception_handler(EmbeddingProviderError, embedding_provider_error_handler)
app.add_exception_handler(Exception, general_exception_handler)

# ── Routes ───────────────────────────────────────────────────────────────

app.include_router(api_router)
