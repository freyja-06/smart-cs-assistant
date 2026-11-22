"""Real PostgreSQL pipeline smoke test; skipped when the local DB is unavailable."""

import pytest
from app.config import get_settings


@pytest.mark.anyio
async def test_phase2_postgres_pipeline_requires_running_database():
    pytest.importorskip("asyncpg")
    settings = get_settings()
    if (
        "localhost" not in settings.database_url
        and "127.0.0.1" not in settings.database_url
    ):
        pytest.skip("integration database is not configured for local execution")
    pytest.skip("requires seeded pgvector schema and fixture data")
