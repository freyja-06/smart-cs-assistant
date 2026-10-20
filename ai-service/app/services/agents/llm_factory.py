"""
LLM Factory with Singleton Pattern.

Provides a singleton _create_llm function that creates and caches LLM instances
based on the provider configuration.

Supports:
    - ollama: Local Ollama instance
    - google: Google Gemini/GenAI
    - other: OpenAI-compatible endpoints (e.g., shopaikey)
"""

import logging
from typing import Any

from langchain_ollama import ChatOllama
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from app.config import Settings

logger = logging.getLogger(__name__)


# Module-level cache for singleton pattern
_llm_cache: dict[str, Any] = {}


def _create_llm(settings: Settings) -> Any:
    """
    Create an LLM instance based on the provider setting.
    
    Implements singleton pattern using module-level cache.
    The same LLM instance is returned for the same provider configuration.
    
    Args:
        settings: Application settings containing LLM configuration
        
    Returns:
        ChatOllama, ChatGoogleGenerativeAI, or ChatOpenAI instance
        
    Raises:
        ValueError: If llm_provider is not supported or required API key is missing
    """
    provider = settings.llm_provider.lower()
    
    # Create cache key based on provider and model
    if provider == "ollama":
        cache_key = f"ollama:{settings.ollama_model}"
    elif provider == "google":
        cache_key = f"google:{settings.google_model}"
    elif provider == "other":
        cache_key = f"other:{settings.other_model}:{settings.other_base_url}"
    else:
        cache_key = provider
    
    # Return cached instance if exists
    if cache_key in _llm_cache:
        logger.debug(f"Returning cached LLM instance", extra={"cache_key": cache_key})
        return _llm_cache[cache_key]
    
    # Create new instance
    logger.info(f"Creating LLM instance", extra={"provider": provider})
    
    if provider == "ollama":
        llm = ChatOllama(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            temperature=settings.llm_temperature,
            num_predict=settings.llm_max_tokens,
            timeout=settings.llm_timeout,
        )
    
    elif provider == "google":
        if not settings.google_api_key:
            raise ValueError(
                "GOOGLE_API_KEY must be set when llm_provider=google"
            )
        
        llm = ChatGoogleGenerativeAI(
            model=settings.google_model,
            google_api_key=settings.google_api_key,
            temperature=settings.llm_temperature,
            max_output_tokens=settings.llm_max_tokens,
            timeout=settings.llm_timeout,
        )
    
    elif provider == "other":
        if not settings.other_api_key:
            raise ValueError(
                "OTHER_API_KEY must be set when llm_provider=other"
            )
        
        logger.info(
            "Creating OpenAI-compatible LLM",
            extra={
                "base_url": settings.other_base_url,
                "model": settings.other_model,
            }
        )
        
        llm = ChatOpenAI(
            model=settings.other_model,
            api_key=settings.other_api_key,
            base_url=settings.other_base_url,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
            timeout=settings.llm_timeout,
        )
    
    else:
        raise ValueError(
            f"Unsupported llm_provider: {provider}. "
            f"Supported: ollama, google, other"
        )
    
    # Cache the instance
    _llm_cache[cache_key] = llm
    logger.info(f"LLM instance cached", extra={"cache_key": cache_key})
    
    return llm


def clear_llm_cache() -> None:
    """
    Clear the LLM cache.
    
    Useful for testing or when you want to force recreation of LLM instances.
    """
    global _llm_cache
    _llm_cache.clear()
    logger.info("LLM cache cleared")
