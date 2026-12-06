"""
Global exception handlers.

Converts common AI/LLM exceptions into standardised JSON error responses
so the backend team always gets a predictable error shape.

Status codes:
    429 — RATE_LIMITED   (too many requests)
    500 — INTERNAL_ERROR (unhandled bug)
    502 — LLM_ERROR      (upstream LLM failure)
    504 — LLM_TIMEOUT    (model didn't respond in time)
"""

import logging
from asyncio import TimeoutError as AsyncTimeoutError

from app.core.llm_errors import LLMProviderError
from app.core.telemetry import format_server_timing, get_spans_summary
from app.schemas.response import ErrorResponse
from fastapi import Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _build_error_response(
    request: Request, status_code: int, error: str, detail: str | None
) -> JSONResponse:
    """Helper to return JSONResponse with standard Server-Timing and X-Request-ID headers."""
    req_id = _request_id(request)
    headers: dict[str, str] = {}
    if req_id:
        headers["X-Request-ID"] = req_id

    # Collect any spans recorded before exception
    timing = get_spans_summary()
    if timing:
        headers["Server-Timing"] = format_server_timing(timing)

    return JSONResponse(
        status_code=status_code,
        content=ErrorResponse(
            error=error,
            detail=detail,
            request_id=req_id,
        ).model_dump(mode="json"),
        headers=headers,
    )


async def timeout_handler(request: Request, exc: AsyncTimeoutError) -> JSONResponse:
    logger.error("LLM timeout: %s", exc)
    return _build_error_response(
        request,
        status_code=504,
        error="LLM_TIMEOUT",
        detail="AI model did not respond in time. Please try again.",
    )


async def llm_provider_error_handler(
    request: Request, exc: LLMProviderError
) -> JSONResponse:
    logger.warning("LLM provider failure: code=%s status=%s", exc.code, exc.status_code)
    return _build_error_response(
        request,
        status_code=exc.status_code,
        error=exc.code,
        detail=str(exc),
    )


async def general_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception: %s", exc)
    debug = getattr(request.app.state, "debug", False)

    # Detect rate limit errors from any provider
    exc_str = str(exc).lower()
    if "rate" in exc_str and "limit" in exc_str:
        return _build_error_response(
            request,
            status_code=429,
            error="RATE_LIMITED",
            detail="Too many requests to AI model. Please wait and retry.",
        )

    # Detect timeout errors
    if "timeout" in exc_str or isinstance(exc, (TimeoutError, AsyncTimeoutError)):
        return _build_error_response(
            request,
            status_code=504,
            error="LLM_TIMEOUT",
            detail="AI model did not respond in time. Please try again.",
        )

    # Generic error
    return _build_error_response(
        request,
        status_code=500,
        error="INTERNAL_ERROR",
        detail=str(exc) if debug else "An unexpected error occurred.",
    )


class EmbeddingProviderError(Exception):
    """Ngoại lệ khi gọi dịch vụ Embedding bên ngoài thất bại hoặc trả dữ liệu sai chuẩn."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


async def embedding_provider_error_handler(
    request: Request, exc: EmbeddingProviderError
) -> JSONResponse:
    logger.error("Embedding provider error: %s", exc.detail)
    return _build_error_response(
        request,
        status_code=502,
        error="EMBEDDING_PROVIDER_ERROR",
        detail=exc.detail,
    )
