# ai-service/tests/test_batch_ingest.py
"""
Unit & API contract tests cho [W2-TV1-T2.2]:
- Chia mini-batch (mặc định batch_size = 32) khi gọi embedding_service.embed()
- Kiểm tra toàn vẹn số lượng vector (len(embeddings) == len(chunks))
- Kiểm tra số chiều từng vector == 768
- Tính nguyên tử: không gọi db.add_all / db.commit nếu có bất kỳ batch nào lỗi
- Bảo toàn 6 trường metadata và chunk_index
- Trả về HTTP 502 ErrorResponse khi provider lỗi hoặc trả lệch số lượng vector
"""

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.core.database import get_db_session
from app.core.dependencies import get_embedding_service
from app.core.exceptions import EmbeddingProviderError
from app.core.ingest_service import ingest_document_chunks
from app.main import app


def _make_sample_chunk(idx: int) -> dict:
    return {
        "chunk_index": idx,
        "content": f"Nội dung hướng dẫn sử dụng mục {idx}: Kiểm tra van cấp nước E10.",
        "metadata": {
            "product_model": "T2310VBTN",
            "category": "washing_machine",
            "doc_type": "manual",
            "page_number": (idx // 3) + 1,
            "file_name": "LG_T2310VBTN_Manual.pdf",
            "section_title": "Bảng mã lỗi & Cách khắc phục",
        },
    }


@pytest.mark.anyio
async def test_ingest_splits_chunks_into_mini_batches_of_32():
    """70 chunks với batch_size=32 phải được chia thành 3 lần gọi embed(): 32, 32, và 6."""
    mock_db = MagicMock()
    mock_db.execute = AsyncMock()
    mock_db.commit = AsyncMock()

    call_sizes: list[int] = []

    async def _fake_embed(texts: list[str], **kwargs):
        call_sizes.append(len(texts))
        return {
            "embedding": [[0.01 * (i + 1)] * 768 for i in range(len(texts))],
            "model": "test-model",
            "dimensions": 768,
            "usage": None,
            "latency_ms": 5.0,
        }

    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.embed.side_effect = _fake_embed

    doc_id = str(uuid.uuid4())
    chunks = [_make_sample_chunk(i) for i in range(70)]

    indexed_count = await ingest_document_chunks(
        db=mock_db,
        embedding_service=mock_embedding_svc,
        document_id=doc_id,
        chunks=chunks,
        batch_size=32,
    )

    assert indexed_count == 70
    assert call_sizes == [32, 32, 6]
    assert mock_embedding_svc.embed.call_count == 3

    mock_db.add_all.assert_called_once()
    saved_records = mock_db.add_all.call_args[0][0]
    assert len(saved_records) == 70
    mock_db.commit.assert_awaited_once()


@pytest.mark.anyio
async def test_ingest_preserves_all_6_metadata_fields_and_document_id():
    """Đảm bảo từng bản ghi DocumentChunk giữ nguyên document_id, chunk_index, content, vector 768d và 6 trường metadata."""
    mock_db = MagicMock()
    mock_db.execute = AsyncMock()
    mock_db.commit = AsyncMock()

    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.embed.return_value = {
        "embedding": [[0.5] * 768, [0.25] * 768],
        "model": "test-model",
        "dimensions": 768,
        "usage": None,
        "latency_ms": 2.0,
    }

    doc_uuid = uuid.uuid4()
    chunks = [_make_sample_chunk(10), _make_sample_chunk(11)]

    count = await ingest_document_chunks(
        db=mock_db,
        embedding_service=mock_embedding_svc,
        document_id=str(doc_uuid),
        chunks=chunks,
    )

    assert count == 2
    saved_records = mock_db.add_all.call_args[0][0]
    first = saved_records[0]
    assert first.document_id == doc_uuid
    assert first.chunk_index == 10
    assert first.content == chunks[0]["content"]
    assert len(first.embedding) == 768
    assert first.chunk_metadata == {
        "product_model": "T2310VBTN",
        "category": "washing_machine",
        "doc_type": "manual",
        "page_number": 4,
        "file_name": "LG_T2310VBTN_Manual.pdf",
        "section_title": "Bảng mã lỗi & Cách khắc phục",
    }


@pytest.mark.anyio
async def test_ingest_aborts_before_db_write_when_provider_returns_fewer_vectors():
    """Nếu batch thứ 2 trả thiếu vector (31 thay vì 32), phải ném EmbeddingProviderError và KHÔNG ghi DB."""
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()

    call_idx = 0

    async def _flaky_embed(texts: list[str], **kwargs):
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            return {"embedding": [[0.1] * 768 for _ in range(len(texts))]}
        # Batch 2 trả thiếu 1 vector
        return {"embedding": [[0.1] * 768 for _ in range(len(texts) - 1)]}

    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.embed.side_effect = _flaky_embed

    chunks = [_make_sample_chunk(i) for i in range(64)]

    with pytest.raises(EmbeddingProviderError, match="Embedding count mismatch"):
        await ingest_document_chunks(
            db=mock_db,
            embedding_service=mock_embedding_svc,
            document_id=str(uuid.uuid4()),
            chunks=chunks,
            batch_size=32,
        )

    mock_db.add_all.assert_not_called()
    mock_db.commit.assert_not_awaited()


@pytest.mark.anyio
async def test_ingest_aborts_when_provider_returns_extra_vectors():
    """Nếu provider trả thừa vector so với số chunk gửi đi, cũng phải ném EmbeddingProviderError."""
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()

    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.embed.return_value = {
        "embedding": [[0.1] * 768, [0.2] * 768, [0.3] * 768],  # 3 vectors cho 2 chunks
    }

    chunks = [_make_sample_chunk(0), _make_sample_chunk(1)]

    with pytest.raises(EmbeddingProviderError, match="Embedding count mismatch"):
        await ingest_document_chunks(
            db=mock_db,
            embedding_service=mock_embedding_svc,
            document_id=None,
            chunks=chunks,
        )

    mock_db.add_all.assert_not_called()
    mock_db.commit.assert_not_awaited()


@pytest.mark.anyio
async def test_ingest_aborts_when_any_vector_dimension_is_not_768():
    """Nếu bất kỳ vector nào trong batch không đủ 768 chiều, phải ném EmbeddingProviderError trước khi ghi DB."""
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()

    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.embed.return_value = {
        "embedding": [[0.1] * 768, [0.2] * 512],  # Vector thứ 2 chỉ có 512 chiều
    }

    chunks = [_make_sample_chunk(0), _make_sample_chunk(1)]

    with pytest.raises(EmbeddingProviderError, match="768"):
        await ingest_document_chunks(
            db=mock_db,
            embedding_service=mock_embedding_svc,
            document_id=None,
            chunks=chunks,
        )

    mock_db.add_all.assert_not_called()
    mock_db.commit.assert_not_awaited()


@pytest.mark.anyio
async def test_ingest_empty_chunks_returns_zero_without_calling_provider():
    """Danh sách chunks rỗng trả về 0 ngay lập tức, không gọi embedding hay DB."""
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_embedding_svc = AsyncMock()

    count = await ingest_document_chunks(
        db=mock_db,
        embedding_service=mock_embedding_svc,
        document_id=None,
        chunks=[],
    )

    assert count == 0
    mock_embedding_svc.embed.assert_not_awaited()
    mock_db.add_all.assert_not_called()
    mock_db.commit.assert_not_awaited()


@pytest.mark.anyio
async def test_ingest_api_returns_502_error_response_on_vector_count_mismatch(client):
    """Endpoint POST /api/v1/ingest phải trả về HTTP 502 ErrorResponse khi lệch số lượng vector."""
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()

    mock_embedding_svc = AsyncMock()
    # Trả về 1 vector trong khi gửi lên 2 chunks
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
                "document_id": str(uuid.uuid4()),
                "chunks": [_make_sample_chunk(0), _make_sample_chunk(1)],
            },
        )
        assert response.status_code == 502
        body = response.json()
        assert body["error"] == "EMBEDDING_PROVIDER_ERROR"
        assert "Embedding count mismatch" in body["detail"]
        mock_db.add_all.assert_not_called()
    finally:
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_ingest_cleans_old_chunks_on_reingest():
    """Trước khi nạp mới hoặc re-ingest, phải xóa sạch chunk cũ của document_id để tránh trùng lặp."""
    mock_db = MagicMock()
    mock_db.execute = AsyncMock()
    mock_db.commit = AsyncMock()

    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.embed.return_value = {
        "embedding": [[0.5] * 768],
        "model": "test-model",
        "dimensions": 768,
        "usage": None,
        "latency_ms": 1.0,
    }

    doc_uuid = uuid.uuid4()
    chunks = [_make_sample_chunk(0)]

    count = await ingest_document_chunks(
        db=mock_db,
        embedding_service=mock_embedding_svc,
        document_id=str(doc_uuid),
        chunks=chunks,
    )

    assert count == 1
    mock_db.execute.assert_awaited_once()
    mock_db.add_all.assert_called_once()
    mock_db.commit.assert_awaited_once()
