"""
LLM Factory with Singleton Pattern.

Provides a singleton _create_llm function that creates and caches LLM instances
based on the provider configuration.

Supports:
    - ollama: Local Ollama instance
    - other: OpenAI-compatible endpoints (e.g., shopaikey)

Google GenAI / Gemini is intentionally NOT supported: it requires a Google API
key and has been removed from this service.
"""

import hashlib
import logging
from typing import Any

from app.config import Settings
from app.core.llm_errors import LLMProviderError
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

logger = logging.getLogger(__name__)


# Module-level cache for singleton pattern
_llm_cache: dict[str, Any] = {}


def _create_openai_llm(
    settings: Settings,
    model: str,
    temperature: float | None,
    reasoning_effort: str | None,
) -> Any:
    """Build the OpenAI-compatible client, including optional reasoning config."""
    llm_kwargs: dict[str, Any] = {
        "model": model,
        "api_key": settings.other_api_key,
        "base_url": settings.other_base_url,
        "temperature": temperature,
        "max_tokens": settings.llm_max_tokens,
        "timeout": settings.llm_timeout,
        "max_retries": 0,
    }
    if reasoning_effort:
        llm_kwargs["extra_body"] = {
            "reasoning_effort": reasoning_effort,
            "thinking": {
                "type": "disabled" if reasoning_effort == "none" else "enabled"
            },
        }
    return ChatOpenAI(**llm_kwargs)


def _create_llm(
    settings: Settings,
    model: str | None = None,
    temperature: float | None = None,
) -> Any:
    """
    Create an LLM instance based on the provider setting.

    Implements singleton pattern using module-level cache.
    The same LLM instance is returned for the same provider configuration.

    Args:
        settings: Application settings containing LLM configuration
        model: Optional model override
        temperature: Optional temperature override

    Returns:
        ChatOllama or ChatOpenAI instance

    Raises:
        ValueError: If llm_provider is not supported or required API key is missing
    """
    provider = settings.llm_provider.lower()
    eff_temp = temperature if temperature is not None else settings.llm_temperature
    reasoning_effort = settings.llm_reasoning_effort if provider == "other" else None

    if provider == "ollama":
        eff_model = model or settings.ollama_model
        endpoint = settings.ollama_base_url
        credential = None
    else:
        if not settings.other_api_key:
            raise LLMProviderError()
        eff_model = model or settings.other_model
        endpoint = settings.other_base_url
        credential = hashlib.sha256(settings.other_api_key.encode("utf-8")).hexdigest()[
            :16
        ]
        if not settings.other_supports_temperature:
            eff_temp = None

    cache_key = f"{provider}:{eff_model}:{endpoint}"
    if credential:
        cache_key += f":{credential}"
    if temperature is not None and temperature != settings.llm_temperature:
        cache_key += f":{eff_temp}"
    if reasoning_effort:
        cache_key += f":reasoning_effort={reasoning_effort}"
    if cache_key in _llm_cache:
        logger.info(
            "Reusing cached LLM instance",
            extra={
                "provider": provider,
                "model": eff_model,
                "endpoint": endpoint,
                "temperature": eff_temp,
                "reasoning_effort": reasoning_effort,
            },
        )
        return _llm_cache[cache_key]

    logger.info(
        "Creating LLM instance",
        extra={
            "provider": provider,
            "model": eff_model,
            "endpoint": endpoint,
            "temperature": eff_temp,
            "reasoning_effort": reasoning_effort,
            "timeout_seconds": settings.llm_timeout,
            "max_tokens": settings.llm_max_tokens,
        },
    )

    if provider == "ollama":
        llm = ChatOllama(
            base_url=settings.ollama_base_url,
            model=eff_model,
            temperature=eff_temp,
            num_predict=settings.llm_max_tokens,
            client_kwargs={"timeout": settings.llm_timeout},
        )

    elif provider == "other":
        llm = _create_openai_llm(settings, eff_model, eff_temp, reasoning_effort)

    else:
        raise ValueError(
            f"Unsupported llm_provider: {provider}. Supported: ollama, other"
        )

    # Cache the instance
    _llm_cache[cache_key] = llm

    return llm


def clear_llm_cache() -> None:
    """
    Clear the LLM cache.

    Useful for testing or when you want to force recreation of LLM instances.
    """
    _llm_cache.clear()
    logger.info("LLM cache cleared")


def warmup_llm(settings: Settings) -> None:
    """
    Safely pre-creates and caches the LLM instance on startup.

    Prevents cold start latency on the first chat request.
    """
    try:
        _create_llm(settings)
        logger.info("LLM pre-warming completed successfully")
    except Exception as exc:
        logger.warning(
            "Failed to pre-warm LLM instance at startup",
            extra={"error_type": type(exc).__name__},
        )
