from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings

# Nguồn sự thật duy nhất cho số chiều vector (khớp với cột vector(768) trong PostgreSQL)
FIXED_EMBEDDING_DIMENSION: int = 768


class Settings(BaseSettings):
    """Central configuration — every field maps to an env var."""

    # ── App ──────────────────────────────────────────────
    app_name: str = "AI Service"
    app_version: str = "1.0.0"
    debug: bool = False

    # ── LLM Provider ────────────────────────────────────
    llm_provider: Literal["ollama", "other"] = "other"

    # ── Ollama ───────────────────────────────────────────
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"

    # ── Other Provider (OpenAI-compatible) ──────────────
    other_api_key: str = ""
    other_base_url: str = "https://api.shopaikey.com/v1"
    other_model: str = "gpt-5.4-mini-2026-03-17"

    # ── Shared LLM settings ─────────────────────────────
    llm_temperature: float = 0.3
    llm_max_tokens: int = 2048
    llm_timeout: float = Field(default=18.0, gt=0, le=60)  # seconds
    other_supports_temperature: bool = True
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    llm_retry_backoff: float = Field(default=0.2, ge=0, le=10)
    llm_retry_max_delay: float = Field(default=2.0, ge=0, le=30)
    llm_fallback_provider: Literal["ollama", "other"] | None = None
    llm_fallback_model: str | None = None

    # ── Embedding & Ingestion ────────────────────────────
    embedding_provider: Literal["ollama", "shopaikey", "local"] = "shopaikey"
    ollama_embedding_model: str = "nomic-embed-text"
    shopaikey_embedding_model: str = "text-embedding-3-small"
    embedding_dimension: int = FIXED_EMBEDDING_DIMENSION
    ingest_batch_size: int = Field(
        default=32,
        ge=1,
        le=512,
        description="Số lượng chunks tối đa trong mỗi lần gọi API embedding",
    )

    # ── Database (pgvector) ──────────────────────────────
    database_url: str = "postgresql://postgres:postgres@localhost:5432/smart_cs_db"

    # Internal ticket dispatch; both secrets are required and intentionally distinct.
    backend_internal_url: str = ""
    ticket_dispatch_secret: SecretStr = SecretStr("")
    ticket_callback_secret: SecretStr = SecretStr("")

    # Document catalog snapshot cache
    document_catalog_freshness_ttl_seconds: float = Field(default=3600, gt=0)
    document_catalog_context_max_entries: int = Field(default=50, ge=1, le=500)
    document_catalog_context_max_chars: int = Field(default=12000, ge=1000, le=100000)

    # ── Server ───────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"

    @field_validator("embedding_dimension")
    @classmethod
    def validate_fixed_embedding_dimension(cls, value: int) -> int:
        if value != FIXED_EMBEDDING_DIMENSION:
            raise ValueError(
                f"embedding_dimension bắt buộc phải bằng {FIXED_EMBEDDING_DIMENSION} "
                f"để khớp với schema PostgreSQL vector({FIXED_EMBEDDING_DIMENSION}) "
                f"(nhận được: {value})."
            )
        return value

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        "extra": "ignore",
    }


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (singleton)."""
    return Settings()
