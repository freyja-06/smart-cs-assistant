"""
Application configuration.

Reads settings from environment variables / .env file.
Uses @lru_cache so .env is loaded only once per process.

Supports multiple LLM providers:
    - ollama (local, free, no API key)
    - google  (Google GenAI / Gemini)
    - other   (OpenAI-compatible API endpoints)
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
    llm_provider: Literal["ollama", "google", "other"] = "other"

    # ── Ollama ───────────────────────────────────────────
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"

    # ── Google GenAI ─────────────────────────────────────
    google_api_key: str = ""
    google_model: str = "gemini-2.5-flash"

    # ── Other Provider (OpenAI-compatible) ──────────────
    other_api_key: str = ""
    other_base_url: str = "https://api.shopaikey.com/v1"
    other_model: str = "gpt-5.4-mini-2026-03-17"

    # ── Shared LLM settings ─────────────────────────────
    llm_temperature: float = 0.7
    llm_max_tokens: int = 2048
    llm_timeout: int = 30  # seconds

    # ── Embedding ────────────────────────────────────────
    embedding_provider: Literal["ollama", "google"] = "google"
    embedding_model: str = "models/text-embedding-004"
    ollama_embedding_model: str = "nomic-embed-text"

    # ── Server ───────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
    }


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (singleton)."""
    return Settings()
