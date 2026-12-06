"""
Shared pytest fixtures.
"""

import os

import pytest
from app.config import get_settings
from app.main import app
from httpx import ASGITransport, AsyncClient
from sse_starlette.sse import AppStatus

os.environ.setdefault("EMBEDDING_PROVIDER", "local")
get_settings.cache_clear()


@pytest.fixture(autouse=True)
def reset_sse_event(monkeypatch):
    # This SSE release stores a single event even though tests create new loops.
    monkeypatch.setattr(AppStatus, "should_exit_event", None)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    """Async test client — no real HTTP server needed."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
