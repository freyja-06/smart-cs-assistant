"""
Comprehensive tests for Server-Timing and Observability instrumentation.

Covers:
1. Successful non-streaming response contains valid Server-Timing header and breakdown.
2. Executed stages appear; unexecuted stages are omitted.
3. Multiple MCP tool calls are accumulated correctly.
4. LLM / Upstream exceptions preserve timing and return Server-Timing on 500/504 responses.
5. Validation errors (422) return Server-Timing with request_total.
6. CORS exposes Server-Timing and X-Request-ID.
7. Streaming SSE /chat/stream yields tokens, timing event with TTFT and stream_total, and done event.
8. SSE handles exceptions safely.
"""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.core.dependencies import get_agent_service
from app.core.telemetry import trace_span
from app.main import app
from httpx import ASGITransport, AsyncClient


@pytest.mark.anyio
async def test_cors_exposes_server_timing():
    """CORS response headers must include Access-Control-Expose-Headers with Server-Timing."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get(
            "/health",
            headers={"Origin": "http://localhost:5173"},
        )
    assert response.status_code == 200
    expose_headers = response.headers.get("access-control-expose-headers", "")
    assert (
        "Server-Timing" in expose_headers or "server-timing" in expose_headers.lower()
    )
    assert "X-Request-ID" in expose_headers or "x-request-id" in expose_headers.lower()


@pytest.mark.anyio
async def test_validation_error_has_server_timing():
    """Validation errors (422) must include request_total in Server-Timing header."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.post("/chat", json={})
    assert response.status_code == 422
    st = response.headers.get("Server-Timing")
    assert st is not None
    assert "request_total;dur=" in st


@pytest.mark.anyio
async def test_timing_omits_unexecuted_stages_and_accumulates_repeats():
    """Executed stages appear in Server-Timing, unexecuted omitted, repeated tools accumulated."""
    mock_result = {
        "answer": "Results found.",
        "model": "shopaikey-model",
        "latency_ms": 320.0,
    }

    async def fake_invoke(*args, **kwargs):
        # Round 1
        async with trace_span("llm_round_1"):
            pass
        # Tool call 1
        async with trace_span("mcp_tool_exec:lookup_error_code"):
            pass
        # Tool call 2 (same tool called again)
        async with trace_span("mcp_tool_exec:lookup_error_code"):
            pass
        # Round 2
        async with trace_span("llm_round_2"):
            pass
        return mock_result

    mock_agent = AsyncMock()
    mock_agent.invoke.side_effect = fake_invoke
    app.dependency_overrides[get_agent_service] = lambda: mock_agent

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/chat", json={"message": "Test error code"})

        assert response.status_code == 200
        st = response.headers.get("Server-Timing")
        assert st is not None
        assert "llm_round_1;dur=" in st
        assert "mcp_tool_exec:lookup_error_code;dur=" in st
        assert "llm_round_2;dur=" in st
        assert "request_total;dur=" in st

        # Unexecuted stage should NOT be present
        assert "mcp_tool_exec:check_warranty_policy" not in st
        assert "postgres_rrf_query" not in st
    finally:
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_exception_preserves_timing_headers():
    """When an exception occurs inside the agent, Server-Timing header is preserved."""

    async def failing_invoke(*args, **kwargs):
        async with trace_span("llm_round_1"):
            pass
        raise RuntimeError("LLM provider disconnected")

    mock_agent = AsyncMock()
    mock_agent.invoke.side_effect = failing_invoke
    app.dependency_overrides[get_agent_service] = lambda: mock_agent

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/chat", json={"message": "Will fail"})

        assert response.status_code == 500
        st = response.headers.get("Server-Timing")
        assert st is not None
        assert "llm_round_1;dur=" in st
        assert "request_total;dur=" in st
    finally:
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_streaming_sse_timing_event():
    """POST /chat/stream should yield token events and a final timing event with ttft and stream_total."""

    async def fake_stream(*args, **kwargs):
        yield "Hello"
        yield " world"

    mock_agent = MagicMock()
    mock_agent.stream = fake_stream
    app.dependency_overrides[get_agent_service] = lambda: mock_agent

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/chat/stream", json={"message": "Stream hello"})

        assert response.status_code == 200
        content = response.text

        # Verify event stream items
        assert "event: token" in content
        assert "event: timing" in content
        assert "event: done" in content

        # Verify timing data payload inside event: timing
        timing_line = None
        for line in content.splitlines():
            if line.startswith("data: ") and '"ttft":' in line:
                timing_line = line[len("data: ") :]
                break

        assert timing_line is not None
        timing_data = json.loads(timing_line)
        assert "ttft" in timing_data
        assert "stream_total" in timing_data
        assert "token_count" in timing_data
        assert timing_data["token_count"] == 2
        assert timing_data["ttft"] >= 0.0
        assert timing_data["stream_total"] >= timing_data["ttft"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_streaming_sse_error_event():
    """POST /chat/stream should emit an error event when the generator raises an exception."""
    import asyncio

    from sse_starlette.sse import AppStatus

    AppStatus.should_exit_event = asyncio.Event()

    async def failing_stream(*args, **kwargs):
        yield "Start"
        raise RuntimeError("Stream error halfway")

    mock_agent = MagicMock()
    mock_agent.stream = failing_stream
    app.dependency_overrides[get_agent_service] = lambda: mock_agent

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/chat/stream", json={"message": "Stream fail"})

        assert response.status_code == 200
        content = response.text
        assert "event: token" in content
        assert "event: error" in content
        assert "Stream error halfway" not in content
        assert "event: done" not in content
        assert '"message"' in content
    finally:
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_request_logging_middleware_is_pure_asgi_and_sets_stream_headers():
    """RequestLoggingMiddleware must not wrap EventSourceResponse in BaseHTTPMiddleware."""
    from app.core.middleware import RequestLoggingMiddleware
    from starlette.middleware.base import BaseHTTPMiddleware

    assert not issubclass(RequestLoggingMiddleware, BaseHTTPMiddleware)

    async def fake_stream(*args, **kwargs):
        yield "Chunk 1"
        yield "Chunk 2"

    mock_agent = MagicMock()
    mock_agent.stream = fake_stream
    app.dependency_overrides[get_agent_service] = lambda: mock_agent

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/chat/stream", json={"message": "Check headers"})

        assert response.status_code == 200
        assert response.headers.get("X-Request-ID")
        st = response.headers.get("Server-Timing")
        assert st is not None
        assert "request_total;dur=" in st
    finally:
        app.dependency_overrides.clear()
