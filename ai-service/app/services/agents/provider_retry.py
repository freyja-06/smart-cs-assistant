import asyncio
import logging
import random
from typing import Awaitable, Callable, TypeVar

from app.config import Settings
from app.core.llm_errors import normalize_llm_exception

T = TypeVar("T")
logger = logging.getLogger(__name__)


async def run_provider_call(
    call: Callable[[], Awaitable[T]], settings: Settings, *, retries: int
) -> T:
    for attempt in range(retries + 1):
        logger.info(
            "Starting LLM provider call",
            extra={
                "provider": settings.llm_provider,
                "model": (
                    settings.other_model
                    if settings.llm_provider.lower() != "ollama"
                    else settings.ollama_model
                ),
                "endpoint": (
                    settings.other_base_url
                    if settings.llm_provider.lower() != "ollama"
                    else settings.ollama_base_url
                ),
                "attempt": attempt + 1,
                "max_attempts": retries + 1,
                "timeout_seconds": settings.llm_timeout,
            },
        )
        try:
            async with asyncio.timeout(settings.llm_timeout):
                result = await call()
                logger.info(
                    "LLM provider call succeeded",
                    extra={
                        "provider": settings.llm_provider,
                        "attempt": attempt + 1,
                    },
                )
                return result
        except Exception as exc:
            failure = normalize_llm_exception(exc)
            if failure is None:
                raise
            if not failure.retryable or attempt == retries:
                response = getattr(exc, "response", None)
                status_code = getattr(response, "status_code", None)
                logger.error(
                    "LLM provider call failed",
                    extra={
                        "error_code": failure.code,
                        "exception_type": type(exc).__name__,
                        "status_code": status_code,
                        "attempt": attempt + 1,
                    },
                )
                raise failure from None
            delay = failure.retry_after
            if delay is None:
                backoff = settings.llm_retry_backoff * (2**attempt)
                delay = min(
                    settings.llm_retry_max_delay, backoff * random.uniform(0.8, 1.2)
                )
            if delay > settings.llm_retry_max_delay:
                raise failure from None
            await asyncio.sleep(delay)
    raise AssertionError("Provider attempt loop did not run")
