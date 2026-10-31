"""
Application configuration.

Reads settings from environment variables / .env file.
Uses @lru_cache so .env is loaded only once per process.

Supports multiple LLM providers (no Google API key required):
    - ollama (local, free, no API key)
    - other  (OpenAI-compatible API endpoints)

Embeddings always run through Ollama (local, free, no API key).
"""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings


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

    # ── Embedding (Ollama only) ──────────────────────────
    ollama_embedding_model: str = "nomic-embed-text"

    # ── Server ───────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        # Bỏ qua biến môi trường cũ (GOOGLE_API_KEY, EMBEDDING_PROVIDER, ...)
        # để deployment không crash sau khi gỡ provider Google.
        "extra": "ignore",
    }

    database_url: str = "postgresql://postgres:postgres@localhost:5432/smart_cs_db"

    # ── Embedding Provider (mở rộng, Ollama vẫn là mặc định) ─
    embedding_provider: Literal["ollama", "shopaikey", "local"] = "shopaikey"
    embedding_dimension: int = 768
    # Dùng lại other_api_key / other_base_url đã có cho LLM "other" khi provider="shopaikey",
    # chỉ thêm tên model embedding riêng vì model chat và model embedding khác nhau.
    shopaikey_embedding_model: str = "text-embedding-3-small"


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (singleton)."""
    return Settings()
