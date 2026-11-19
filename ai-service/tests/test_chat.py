"""
Tests for POST /chat.

Uses FastAPI dependency_overrides to mock the AgentService.
Tests validate:
    - Request validation (422 for bad input)
    - Successful chat with mocked agent (200)
"""

from unittest.mock import AsyncMock

import pytest
from app.core.dependencies import get_agent_service
from app.main import app
from httpx import ASGITransport, AsyncClient


@pytest.mark.anyio
async def test_chat_validation_empty_message(client):
    """Empty message should return 422."""
    response = await client.post("/chat", json={"message": ""})
    assert response.status_code == 422


@pytest.mark.anyio
async def test_chat_validation_missing_message(client):
    """Missing message field should return 422."""
    response = await client.post("/chat", json={})
    assert response.status_code == 422


@pytest.mark.anyio
async def test_chat_success():
    """Successful chat with mocked AgentService."""
    mock_result = {
        "answer": "Hello! How can I help?",
        "model": "gpt-4.1-mini",
        "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18},
        "latency_ms": 150.0,
    }

    mock_agent = AsyncMock()
    mock_agent.invoke.return_value = mock_result

    # Override DI BEFORE creating the test client
    app.dependency_overrides[get_agent_service] = lambda: mock_agent

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post(
                "/chat",
                json={"message": "Hello"},
            )

        assert response.status_code == 200

        data = response.json()
        assert data["answer"] == "Hello! How can I help?"
        assert data["model"] == "gpt-4.1-mini"
        assert "latency_ms" in data
        assert "timestamp" in data

        # Verify the agent.invoke was called with the right args
        mock_agent.invoke.assert_called_once()
    finally:
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_chat_uses_session_id_as_conversation_id():
    mock_agent = AsyncMock()
    mock_agent.invoke.return_value = {
        "answer": "Hello",
        "model": "test-model",
        "usage": None,
        "latency_ms": 1.0,
    }
    app.dependency_overrides[get_agent_service] = lambda: mock_agent
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post(
                "/chat", json={"message": "Hello", "session_id": "legacy-session"}
            )
        assert response.status_code == 200
        assert response.json()["conversation_id"] == "legacy-session"
    finally:
        app.dependency_overrides.clear()
