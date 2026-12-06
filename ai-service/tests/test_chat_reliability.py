"""Reliability contract tests for the deterministic chat API."""

import json
import re

import pytest
from app.core.dependencies import get_agent_service
from app.core.llm_errors import LLMProviderError
from app.core.telemetry import trace_span
from app.main import app


class _ReliableAgent:
    async def invoke(self, message: str, **kwargs):
        async with trace_span("deterministic_invoke", {}):
            pass
        return {
            "answer": f"echo: {message}",
            "model": "deterministic-test",
            "usage": None,
            "latency_ms": 12.5,
            "citations": None,
            "safety_warning": None,
        }

    async def stream(self, message: str, **kwargs):
        yield "ok"


class _ProviderFailureAgent:
    async def invoke(self, message: str, **kwargs):
        raise LLMProviderError("RATE_LIMITED")

    async def stream(self, message: str, **kwargs):
        raise LLMProviderError("RATE_LIMITED")
        yield  # pragma: no cover


class _UnexpectedFailureAgent:
    async def invoke(self, message: str, **kwargs):
        raise RuntimeError("private upstream detail")

    async def stream(self, message: str, **kwargs):
        raise RuntimeError("private upstream detail")
        yield  # pragma: no cover


def _event_names(body: str) -> list[str]:
    return re.findall(r"event: ([^\r\n]+)", body)


def _last_event_data(body: str) -> dict:
    payloads = re.findall(r"data: ([^\r\n]+)", body)
    return json.loads(payloads[-1])


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_chat_invoke_emits_server_timing_from_trace_spans(client):
    app.dependency_overrides[get_agent_service] = lambda: _ReliableAgent()

    response = await client.post("/api/v1/chat", json={"message": "hello"})

    assert response.status_code == 200
    assert response.json()["answer"] == "echo: hello"
    assert "Server-Timing" in response.headers
    assert "deterministic_invoke" in response.headers["Server-Timing"]
    assert response.json()["timing"]["deterministic_invoke"] >= 0


@pytest.mark.anyio
async def test_stream_provider_error_is_normalized_without_private_detail(client):
    app.dependency_overrides[get_agent_service] = lambda: _ProviderFailureAgent()

    response = await client.post("/api/v1/chat/stream", json={"message": "hello"})

    assert response.status_code == 200
    body = response.text
    assert "event: error" in body
    assert '"code": "RATE_LIMITED"' in body
    assert "private upstream detail" not in body


@pytest.mark.anyio
async def test_stream_unexpected_error_is_generic(client):
    app.dependency_overrides[get_agent_service] = lambda: _UnexpectedFailureAgent()

    response = await client.post("/api/v1/chat/stream", json={"message": "hello"})

    assert response.status_code == 200
    body = response.text
    assert _event_names(body) == ["error"]
    assert "private upstream detail" not in body
    assert "không thể hoàn tất" in _last_event_data(body)["message"]
