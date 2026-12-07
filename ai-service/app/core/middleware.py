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
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)


def _apply_observability_headers(
    headers: MutableHeaders, request_id: str, latency_ms: float
) -> None:
    headers["X-Request-ID"] = request_id
    existing_st = headers.get("Server-Timing")
    timing_summary = get_spans_summary()
    if "request_total" not in timing_summary:
        timing_summary["request_total"] = round(latency_ms, 1)

    if not existing_st:
        headers["Server-Timing"] = format_server_timing(timing_summary)
    elif "request_total" not in existing_st:
        headers["Server-Timing"] = f"{existing_st}, request_total;dur={latency_ms:.1f}"


class RequestLoggingMiddleware:
    """Pure ASGI middleware logging requests with X-Request-ID & Server-Timing.

    Avoids Starlette BaseHTTPMiddleware so EventSourceResponse SSE streams pass
    directly through ASGI `send` without intermediate memory-stream wrapping.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex[:8]
        scope.setdefault("state", {})["request_id"] = request_id
        reset_current_spans()

        method = scope.get("method", "")
        path = scope.get("path", "")
        start = time.perf_counter()

        logger.info("→ %s %s", method, path, extra={"request_id": request_id})

        status_code = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                header_latency_ms = (time.perf_counter() - start) * 1000
                headers = MutableHeaders(scope=message)
                _apply_observability_headers(headers, request_id, header_latency_ms)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
            latency_ms = (time.perf_counter() - start) * 1000
            logger.info(
                "← %s %s [%s] %dms",
                method,
                path,
                status_code,
                latency_ms,
                extra={"request_id": request_id, "latency_ms": latency_ms},
            )
        except Exception as exc:
            latency_ms = (time.perf_counter() - start) * 1000
            logger.error(
                "✗ %s %s ERROR %dms — %s",
                method,
                path,
                latency_ms,
                exc,
                extra={"request_id": request_id},
            )
            if response_started:
                raise
            from app.core.exceptions import general_exception_handler

            request = Request(scope, receive)
            response = await general_exception_handler(request, exc)
            _apply_observability_headers(
                MutableHeaders(raw=response.raw_headers), request_id, latency_ms
            )
            await response(scope, receive, send)
