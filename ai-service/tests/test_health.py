"""
Tests for GET /health.
"""

import pytest


@pytest.mark.anyio
async def test_health_returns_ok(client):
    response = await client.get("/health")
    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "ok"
    assert "version" in data
    assert "model" in data
    assert "timestamp" in data


@pytest.mark.anyio
async def test_health_has_request_id_header(client):
    response = await client.get("/health")
    assert "x-request-id" in response.headers
