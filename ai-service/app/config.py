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
    llm_temperature: float = 0.7
    llm_max_tokens: int = 2048
    llm_timeout: int = 30  # seconds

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
