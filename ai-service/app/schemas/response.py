"""
Response schemas — guarantees a consistent JSON contract for every endpoint.
"""

from datetime import datetime, timezone

from pydantic import BaseModel, Field


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ── Chat ─────────────────────────────────────────────────────────────────


class ChatResponse(BaseModel):
    """Successful response from POST /chat."""

    answer: str
    model: str
    conversation_id: str | None = None
    usage: dict | None = None
    latency_ms: float
    timing: dict[str, float] | None = None
    citations: list[dict] | None = None
    safety_warning: str | None = None
    timestamp: datetime = Field(default_factory=_utcnow)


# ── Embedding ────────────────────────────────────────────────────────────


class EmbeddingResponse(BaseModel):
    """Successful response from POST /embedding."""

    embedding: list[list[float]]
    model: str
    dimensions: int
    usage: dict | None = None
    latency_ms: float


# ── Health ───────────────────────────────────────────────────────────────


class HealthResponse(BaseModel):
    """Response from GET /health."""

    status: str = "ok"
    version: str
    model: str
    timestamp: datetime = Field(default_factory=_utcnow)


# ── Error ────────────────────────────────────────────────────────────────


class ErrorResponse(BaseModel):
    """Standardised error envelope returned by all exception handlers."""

    error: str
    detail: str | None = None
    request_id: str | None = None
    timestamp: datetime = Field(default_factory=_utcnow)


class IngestResponse(BaseModel):
    """Response từ POST /api/v1/ingest."""

    status: str = "success"
    document_id: str | None = None
    chunks_indexed: int


class IngestTriggerResponse(BaseModel):
    """Response HTTP 202 Accepted từ POST /api/v1/ingest/trigger."""

    status: str = "accepted"
    message: str = "Ingestion job started in background"
    document_id: str
    stream_url: str
    timestamp: datetime = Field(default_factory=_utcnow)
