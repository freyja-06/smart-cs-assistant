# ai-service/tests/test_ingest_and_embedding.py
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.config import Settings
from app.core.database import get_db_session
from app.core.dependencies import get_embedding_service
from app.core.exceptions import EmbeddingProviderError
from app.core.ingest_service import ingest_document_chunks
from app.main import app
from app.services.embedding import ShopaikeyEmbeddingService
from pydantic import ValidationError


def test_config_rejects_non_768_embedding_dimension():
    """Mục 4: Thay đổi embedding_dimension khác 768 phải bị chặn."""
    with pytest.raises(ValidationError, match="768"):
        Settings(_env_file=None, embedding_dimension=1536)


def test_shopaikey_embedding_requires_api_key_in_constructor():
    """Mục 6: Khởi tạo ShopaikeyEmbeddingService thiếu credential phải báo lỗi ngay."""
    settings = Settings(
        _env_file=None,
        embedding_provider="shopaikey",
        embedding_api_key="   ",
        embedding_base_url="   ",
        other_api_key="   ",
    )
    with pytest.raises(ValueError, match="EMBEDDING_API_KEY"):
        ShopaikeyEmbeddingService(settings)


@pytest.mark.anyio
async def test_ingest_service_raises_when_vector_count_mismatches_chunks():
    """Mục 1: Nếu provider trả thiếu hoặc thừa vector so với số chunk, phải báo lỗi và không commit."""
    mock_db = AsyncMock()
    mock_embedding_svc = AsyncMock()
    # Gửi 2 chunks nhưng provider chỉ trả về 1 vector
    mock_embedding_svc.embed.return_value = {
        "embedding": [[0.1] * 768],
        "model": "mock",
        "dimensions": 768,
        "usage": None,
        "latency_ms": 1.0,
    }

    chunks = [
        {"chunk_index": 0, "content": "Chunk 1", "metadata": {}},
        {"chunk_index": 1, "content": "Chunk 2", "metadata": {}},
    ]

    with pytest.raises(EmbeddingProviderError, match="Embedding count mismatch"):
        await ingest_document_chunks(
            db=mock_db,
            embedding_service=mock_embedding_svc,
            document_id=None,
            chunks=chunks,
        )

    mock_db.add_all.assert_not_called()
    mock_db.commit.assert_not_called()


@pytest.mark.anyio
async def test_ingest_service_validates_document_id_before_embedding():
    """document_id không hợp lệ phải bị chặn trước khi gọi provider embedding."""
    mock_db = AsyncMock()
    mock_embedding_svc = AsyncMock()
    chunks = [{"chunk_index": 0, "content": "Chunk 1", "metadata": {}}]

    with pytest.raises(ValueError, match="document_id"):
        await ingest_document_chunks(
            db=mock_db,
            embedding_service=mock_embedding_svc,
            document_id="not-a-uuid",
            chunks=chunks,
        )

    mock_embedding_svc.embed.assert_not_called()
    mock_db.add_all.assert_not_called()
    mock_db.commit.assert_not_called()


@pytest.mark.anyio
async def test_ingest_endpoint_rejects_invalid_document_id_before_embedding(client):
    """document_id sai định dạng phải trả 422 và không tốn lượt gọi embedding provider."""
    mock_db = AsyncMock()
    mock_embedding_svc = AsyncMock()

    async def _override_db():
        yield mock_db

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_embedding_service] = lambda: mock_embedding_svc

    try:
        response = await client.post(
            "/api/v1/ingest",
            json={
                "document_id": "not-a-uuid",
                "chunks": [{"chunk_index": 0, "content": "Test chunk", "metadata": {}}],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    mock_embedding_svc.embed.assert_not_called()


@pytest.mark.anyio
async def test_ingest_endpoint_accepts_valid_uuid_document_id(client):
    """document_id hợp lệ vẫn được lưu và trả về dạng chuỗi UUID."""
    document_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.execute = AsyncMock()
    mock_db.commit = AsyncMock()
    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.embed.return_value = {
        "embedding": [[0.1] * 768],
        "model": "mock",
        "dimensions": 768,
        "usage": None,
        "latency_ms": 1.0,
    }

    async def _override_db():
        yield mock_db

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_embedding_service] = lambda: mock_embedding_svc

    try:
        response = await client.post(
            "/api/v1/ingest",
            json={
                "document_id": str(document_id),
                "chunks": [{"chunk_index": 0, "content": "Test chunk", "metadata": {}}],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    assert body["document_id"] == str(document_id)
    assert body["chunks_indexed"] == 1
    mock_embedding_svc.embed.assert_awaited_once()


@pytest.mark.anyio
async def test_ingest_endpoint_returns_502_on_embedding_provider_error(client):
    """Mục 3: Lỗi từ Embedding Provider phải được chuyển thành HTTP 502 ErrorResponse."""
    mock_db = AsyncMock()
    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.embed.side_effect = EmbeddingProviderError(
        "Upstream embedding API returned 503"
    )

    async def _override_db():
        yield mock_db

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_embedding_service] = lambda: mock_embedding_svc

    try:
        response = await client.post(
            "/api/v1/ingest",
            json={
                "chunks": [{"chunk_index": 0, "content": "Test chunk", "metadata": {}}]
            },
        )
        assert response.status_code == 502
        body = response.json()
        assert body["error"] == "EMBEDDING_PROVIDER_ERROR"
        assert "Upstream embedding API" in body["detail"]
    finally:
        app.dependency_overrides.clear()
