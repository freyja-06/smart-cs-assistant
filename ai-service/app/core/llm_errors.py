import math
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx
from ollama import ResponseError
from openai import (
    APIConnectionError,
    APIResponseValidationError,
    APIStatusError,
    APITimeoutError,
)


class LLMProviderError(Exception):
    def __init__(
        self,
        code: str = "LLM_ERROR",
        *,
        retryable: bool = False,
        retry_after: float | None = None,
    ) -> None:
        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after
        self.status_code, detail = {
            "LLM_TIMEOUT": (
                504,
                "Hệ thống hỗ trợ AI phản hồi quá chậm. Bạn vui lòng thử lại sau.",
            ),
            "RATE_LIMITED": (
                429,
                "Hệ thống hỗ trợ AI đang bận. Bạn vui lòng thử lại sau.",
            ),
            "LLM_ERROR": (
                502,
                "Hệ thống hỗ trợ AI hiện đang tạm thời gián đoạn. Bạn vui lòng thử lại sau.",
            ),
            "MCP_TOOL_ERROR": (
                502,
                "Hiện tại mình chưa thể hoàn thành yêu cầu tra cứu này. Bạn vui lòng thử lại sau.",
            ),
        }[code]
        super().__init__(detail)


def _retry_after(headers: httpx.Headers) -> float | None:
    value = headers.get("retry-after")
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            deadline = parsedate_to_datetime(value)
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            seconds = (deadline - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, OverflowError):
            return None
    return max(0.0, seconds) if math.isfinite(seconds) else None


def normalize_llm_exception(exc: Exception) -> LLMProviderError | None:
    if isinstance(exc, LLMProviderError):
        return exc
    if isinstance(exc, (TimeoutError, APITimeoutError, httpx.TimeoutException)):
        return LLMProviderError("LLM_TIMEOUT", retryable=True)
    if isinstance(
        exc,
        (
            APIConnectionError,
            ConnectionError,
            httpx.NetworkError,
            httpx.RemoteProtocolError,
        ),
    ):
        return LLMProviderError(retryable=True)
    if isinstance(exc, APIResponseValidationError):
        return LLMProviderError()
    if isinstance(exc, (APIStatusError, httpx.HTTPStatusError, ResponseError)):
        response = getattr(exc, "response", None)
        status = response.status_code if response is not None else exc.status_code
        retry_after = _retry_after(response.headers) if response is not None else None
        return LLMProviderError(
            "RATE_LIMITED" if status == 429 else "LLM_ERROR",
            retryable=status in {408, 429, 500, 502, 503, 504},
            retry_after=retry_after,
        )
    return None
