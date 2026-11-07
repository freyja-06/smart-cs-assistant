"""
Tests for GET /metrics and Server-Timing header & timing field in POST /chat.
"""

from unittest.mock import AsyncMock

from app.core.dependencies import get_agent_service
from app.core.metrics import metrics_collector
from app.core.telemetry import trace_span
from app.main import app
from httpx import ASGITransport, AsyncClient
import pytest


@pytest.fixture(autouse=True)
def reset_metrics():
    """Reset metrics collector before and after each test."""
    metrics_collector.reset()
    yield
    metrics_collector.reset()


@pytest.mark.anyio
async def test_get_metrics_endpoint_initial():
    """GET /metrics should return 200 and Prometheus exposition format."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/metrics")

    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    content = response.text
    assert "chat_requests_total 0" in content
    assert "chat_latency_seconds_count 0" in content
    assert "chat_latency_seconds_sum 0.000000" in content


@pytest.mark.anyio
async def test_chat_returns_server_timing_and_timing_field():
    """POST /chat and POST /api/v1/chat should return Server-Timing header and timing field."""
    mock_result = {
        "answer": "Here is the response.",
        "model": "gpt-4.1-mini",
        "usage": {"prompt_tokens": 12, "completion_tokens": 15, "total_tokens": 27},
        "latency_ms": 250.5,
    }

    async def fake_invoke(*args, **kwargs):
        async with trace_span("llm_round_1"):
            pass
        async with trace_span("mcp_tool_exec:lookup_error_code"):
            pass
        return mock_result

    mock_agent = AsyncMock()
    mock_agent.invoke.side_effect = fake_invoke

    app.dependency_overrides[get_agent_service] = lambda: mock_agent

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            # Test POST /chat
            response = await ac.post("/chat", json={"message": "Help with error E01"})
            assert response.status_code == 200

            # Verify Server-Timing header
            server_timing = response.headers.get("Server-Timing")
            assert server_timing is not None
            assert "llm_round_1;dur=" in server_timing
            assert "mcp_tool_exec:lookup_error_code;dur=" in server_timing
            assert "total;dur=250.5" in server_timing

            # Verify response JSON timing field
            data = response.json()
            assert "timing" in data
            assert data["timing"] is not None
            assert "llm_round_1" in data["timing"]
            assert "mcp_tool_exec:lookup_error_code" in data["timing"]

            # Test POST /api/v1/chat
            v1_response = await ac.post(
                "/api/v1/chat", json={"message": "Help with error E01"}
            )
            assert v1_response.status_code == 200
            assert v1_response.headers.get("Server-Timing") is not None
            assert v1_response.json()["timing"] is not None

            # Now verify /metrics reflects the 2 chat requests and tool invocations
            metrics_resp = await ac.get("/metrics")
            assert metrics_resp.status_code == 200
            metrics_text = metrics_resp.text
            assert "chat_requests_total 2" in metrics_text
            assert "chat_latency_seconds_count 2" in metrics_text
            assert (
                'mcp_tools_invocations_total{tool="lookup_error_code"} 2'
                in metrics_text
            )

    finally:
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_metrics_collector_manual_recording():
    """Test manual recording on MetricsCollector."""
    metrics_collector.record_mcp_tool_invocation("search_user_manuals", 3)
    text = metrics_collector.generate_prometheus_metrics()
    assert 'mcp_tools_invocations_total{tool="search_user_manuals"} 3' in text
