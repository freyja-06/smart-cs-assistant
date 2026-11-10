"""
Custom middleware.

RequestLoggingMiddleware
  • Assigns a short request-id to every request.
  • Initializes span context for request tracing.
  • Logs incoming request and outgoing response with latency.
  • Adds ``X-Request-ID`` and ensures ``Server-Timing`` header on the response.
"""

import logging
import time
import uuid

from app.core.telemetry import (
    format_server_timing,
    get_spans_summary,
    reset_current_spans,
)
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log every request/response with a unique request-id and latency, ensuring telemetry context."""

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = uuid.uuid4().hex[:8]
        request.state.request_id = request_id
        reset_current_spans()

        start = time.perf_counter()

        logger.info(
            "→ %s %s",
            request.method,
            request.url.path,
            extra={"request_id": request_id},
        )

        try:
            response: Response = await call_next(request)

            latency_ms = (time.perf_counter() - start) * 1000
            logger.info(
                "← %s %s [%s] %dms",
                request.method,
                request.url.path,
                response.status_code,
                latency_ms,
                extra={"request_id": request_id, "latency_ms": latency_ms},
            )

            response.headers["X-Request-ID"] = request_id

            # Ensure Server-Timing header exists on HTTP responses (including validation errors or handler responses)
            existing_st = response.headers.get("Server-Timing")
            timing_summary = get_spans_summary()
            if "request_total" not in timing_summary:
                timing_summary["request_total"] = round(latency_ms, 1)

            if not existing_st:
                response.headers["Server-Timing"] = format_server_timing(timing_summary)
            elif "request_total" not in existing_st:
                # Append request_total to existing Server-Timing
                response.headers["Server-Timing"] = (
                    f"{existing_st}, request_total;dur={latency_ms:.1f}"
                )

            return response

        except Exception as exc:
            latency_ms = (time.perf_counter() - start) * 1000
            logger.error(
                "✗ %s %s ERROR %dms — %s",
                request.method,
                request.url.path,
                latency_ms,
                exc,
                extra={"request_id": request_id},
            )
            # When an unhandled exception escapes through middleware, convert to structured 500 response
            from app.core.exceptions import general_exception_handler

            response = await general_exception_handler(request, exc)
            response.headers["X-Request-ID"] = request_id
            timing_summary = get_spans_summary()
            if "request_total" not in timing_summary:
                timing_summary["request_total"] = round(latency_ms, 1)
            response.headers["Server-Timing"] = format_server_timing(timing_summary)
            return response
