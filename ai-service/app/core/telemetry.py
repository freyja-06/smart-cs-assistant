"""
Structured Tracing & Span Instrumentation module.

Provides concurrency-safe tracing using contextvars for async requests.
"""

import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any, AsyncGenerator

# ContextVar storing list of span dicts for current async context
_current_spans: ContextVar[list[dict[str, Any]]] = ContextVar(
    "_current_spans", default=None
)


def get_current_spans() -> list[dict[str, Any]]:
    """Return a list of recorded span dicts in the current async context."""
    spans = _current_spans.get()
    if spans is None:
        return []
    return list(spans)


def reset_current_spans() -> None:
    """Clear the recorded spans in the current context."""
    _current_spans.set([])


def get_spans_summary() -> dict[str, float]:
    """Return a dict mapping {span_name: duration_ms} for convenient timing metrics.

    If a span name appears multiple times, the latest duration is used or
    durations are mapped by span_name.
    """
    spans = _current_spans.get() or []
    summary: dict[str, float] = {}
    for span in spans:
        summary[span["name"]] = span.get("duration_ms", 0.0)
    return summary


@asynccontextmanager
async def trace_span(
    span_name: str, attributes: dict[str, Any] | None = None
) -> AsyncGenerator[dict[str, Any], None]:
    """Async context manager that records span timing, status, and attributes.

    Records:
    - name: str
    - start_time: float (epoch timestamp)
    - end_time: float (epoch timestamp)
    - duration_ms: float (milliseconds elapsed)
    - status: "OK" or "ERROR"
    - attributes: dict[str, Any]
    - error: str (optional, if status is ERROR)
    """
    spans = _current_spans.get()
    if spans is None:
        spans = []
        _current_spans.set(spans)

    span: dict[str, Any] = {
        "name": span_name,
        "attributes": dict(attributes or {}),
        "status": "OK",
    }
    start_perf = time.perf_counter()
    span["start_time"] = time.time()

    try:
        yield span
    except Exception as exc:
        span["status"] = "ERROR"
        span["error"] = str(exc)
        raise
    finally:
        end_perf = time.perf_counter()
        span["end_time"] = time.time()
        span["duration_ms"] = round((end_perf - start_perf) * 1000, 3)
        spans.append(span)
