from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    YamlConfigSettingsSource,
)

# Nguồn sự thật duy nhất cho số chiều vector (khớp với cột vector(768) trong PostgreSQL)
FIXED_EMBEDDING_DIMENSION: int = 768
PIPELINE_TUNING_YAML_PATH: Path = (
    Path(__file__).resolve().parents[1] / "config" / "pipeline_tuning.yaml"
)


class PipelineTuningSettings(BaseModel):
    """Centralized thresholds and weights for the deterministic RAG pipeline."""

    max_query_chars: int = Field(default=10_000, ge=100, le=50_000)
    conversation_history_window: int = Field(default=6, ge=1, le=20)
    brand_fuzzy_auto_threshold: float = Field(default=0.88, ge=0.0, le=1.0)
    brand_ambiguity_margin: float = Field(default=0.12, ge=0.0, le=1.0)
    model_fuzzy_candidate_threshold: float = Field(default=0.78, ge=0.0, le=1.0)
    max_sub_queries: int = Field(default=4, ge=1, le=8)
    rrf_k: int = Field(default=60, ge=1, le=500)
    rrf_vector_weight: float = Field(default=1.0, ge=0.0, le=10.0)
    rrf_fts_weight: float = Field(default=0.8, ge=0.0, le=10.0)
    rrf_exact_keyword_boost: float = Field(default=1.5, ge=0.0, le=10.0)
    min_sim_model_scoped: float = Field(default=0.45, ge=0.0, le=1.0)
    min_sim_brand_scoped: float = Field(default=0.50, ge=0.0, le=1.0)
    min_sim_unscoped: float = Field(default=0.65, ge=0.0, le=1.0)
    min_sim_warranty_general: float = Field(default=0.35, ge=0.0, le=1.0)
    pgvector_iterative_scan: Literal["off", "relaxed_order", "strict_order"] = "off"
    pgvector_max_scan_tuples: int = Field(default=20_000, ge=100, le=200_000)
    min_evidence_rrf_score: float = Field(default=0.015, ge=0.0, le=1.0)
    rrf_scale_reference_k: int = Field(default=60, ge=1, le=500)
    max_chunks_per_subquery: int = Field(default=5, ge=1, le=20)
    max_total_context_chunks: int = Field(default=8, ge=1, le=30)
    conflict_detection_enabled: bool = True
    max_selected_sources: int = Field(default=10, ge=1, le=50)
    max_concurrent_retrievals: int = Field(default=4, ge=1, le=16)
    retrieval_timeout_seconds: float = Field(default=8.0, gt=0.1, le=60.0)
    retrieval_retry_attempts: int = Field(default=2, ge=1, le=4)
    allowed_tenant_scopes: list[str] = Field(default_factory=lambda: ["default"])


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
    llm_timeout: float = Field(default=18.0, gt=0, le=60)
    chat_turn_timeout_seconds: float = Field(default=60.0, gt=0, le=180)
    other_supports_temperature: bool = True
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    llm_retry_backoff: float = Field(default=0.2, ge=0, le=10)
    llm_retry_max_delay: float = Field(default=2.0, ge=0, le=30)
    llm_fallback_provider: Literal["ollama", "other"] | None = None
    llm_fallback_model: str | None = None

    # DeepSeek/OpenAI-compatible reasoning control. Empty = provider default.
    llm_reasoning_effort: (
        Literal["none", "low", "medium", "high", "max", "xhigh"] | None
    ) = None

    # ── Embedding & Ingestion ────────────────────────────
    embedding_provider: Literal["ollama", "shopaikey", "local"] = "shopaikey"

    # Dedicated credentials for OpenAI-compatible embedding endpoints.
    # Leave empty to fall back to OTHER_API_KEY / OTHER_BASE_URL (legacy behaviour).
    embedding_api_key: str = ""
    embedding_base_url: str = ""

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
    database_url: str = "postgresql://postgres:postgres@localhost:5433/smart_cs_db"

    # Internal ticket dispatch; both secrets are required and intentionally distinct.
    backend_internal_url: str = ""
    ticket_dispatch_secret: SecretStr = SecretStr("")
    ticket_callback_secret: SecretStr = SecretStr("")

    # Document catalog snapshot cache
    document_catalog_freshness_ttl_seconds: float = Field(default=3600, gt=0)
    document_catalog_context_max_entries: int = Field(default=50, ge=1, le=500)
    document_catalog_context_max_chars: int = Field(default=12000, ge=1000, le=100000)

    # Deterministic pipeline weights & thresholds
    pipeline_tuning: PipelineTuningSettings = Field(
        default_factory=PipelineTuningSettings
    )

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

    @field_validator("llm_reasoning_effort", mode="before")
    @classmethod
    def normalize_reasoning_effort(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip().lower()
            return normalized or None
        return value

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        sources: list[PydanticBaseSettingsSource] = [
            init_settings,
            env_settings,
            dotenv_settings,
        ]
        if PIPELINE_TUNING_YAML_PATH.is_file():
            sources.append(
                YamlConfigSettingsSource(
                    settings_cls, yaml_file=PIPELINE_TUNING_YAML_PATH
                )
            )
        sources.append(file_secret_settings)
        return tuple(sources)

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        "env_nested_delimiter": "__",
        "extra": "ignore",
    }


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (singleton)."""
    return Settings()
