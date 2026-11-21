import asyncio
import random
from typing import Awaitable, Callable, TypeVar

from app.config import Settings
from app.core.llm_errors import normalize_llm_exception

T = TypeVar("T")


async def run_provider_call(
    call: Callable[[], Awaitable[T]], settings: Settings, *, retries: int
) -> T:
    for attempt in range(retries + 1):
        try:
            async with asyncio.timeout(settings.llm_timeout):
                return await call()
        except Exception as exc:
            failure = normalize_llm_exception(exc)
            if failure is None:
                raise
            if not failure.retryable or attempt == retries:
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
