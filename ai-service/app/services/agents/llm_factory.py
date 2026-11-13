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

import logging
from typing import Any

from app.config import Settings
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

logger = logging.getLogger(__name__)


# Module-level cache for singleton pattern
_llm_cache: dict[str, Any] = {}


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

    # Create cache key based on provider, model, and temperature
    is_custom_temp = temperature is not None and temperature != settings.llm_temperature
    if provider == "ollama":
        eff_model = model or settings.ollama_model
        cache_key = (
            f"ollama:{eff_model}:{eff_temp}"
            if is_custom_temp
            else f"ollama:{eff_model}"
        )
    elif provider == "other":
        eff_model = model or settings.other_model
        cache_key = (
            f"other:{eff_model}:{settings.other_base_url}:{eff_temp}"
            if is_custom_temp
            else f"other:{eff_model}:{settings.other_base_url}"
        )
    else:
        eff_model = model or "default"
        cache_key = (
            f"{provider}:{eff_model}:{eff_temp}"
            if is_custom_temp
            else f"{provider}:{eff_model}"
        )

    # Return cached instance if exists
    if cache_key in _llm_cache:
        logger.debug("Returning cached LLM instance", extra={"cache_key": cache_key})
        return _llm_cache[cache_key]

    # Create new instance
    logger.info(
        "Creating LLM instance", extra={"provider": provider, "cache_key": cache_key}
    )

    if provider == "ollama":
        llm = ChatOllama(
            base_url=settings.ollama_base_url,
            model=eff_model,
            temperature=eff_temp,
            num_predict=settings.llm_max_tokens,
            timeout=settings.llm_timeout,
        )

    elif provider == "other":
        if not settings.other_api_key:
            raise ValueError("OTHER_API_KEY must be set when llm_provider=other")

        logger.info(
            "Creating OpenAI-compatible LLM",
            extra={
                "base_url": settings.other_base_url,
                "model": eff_model,
            },
        )

        llm = ChatOpenAI(
            model=eff_model,
            api_key=settings.other_api_key,
            base_url=settings.other_base_url,
            temperature=eff_temp,
            max_tokens=settings.llm_max_tokens,
            timeout=settings.llm_timeout,
        )

    else:
        raise ValueError(
            f"Unsupported llm_provider: {provider}. Supported: ollama, other"
        )

    # Cache the instance
    _llm_cache[cache_key] = llm
    logger.info("LLM instance cached", extra={"cache_key": cache_key})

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
            extra={"error": str(exc)},
        )
