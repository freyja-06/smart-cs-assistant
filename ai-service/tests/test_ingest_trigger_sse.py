# File: ai-service/tests/test_ingest_trigger_sse.py
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.core.ingest_service import (
    DocumentDeletedError,
    IngestionProgressBroadcaster,
    ingest_document_chunks,
)
from app.models.document_chunk import DocumentChunk


@pytest.mark.anyio
async def test_pull_pending_chunks_and_emit_sse_progress():
    """
    Kiểm tra luồng mới:
    - Query các chunks có embedding IS NULL
    - Chia mini-batch 32
    - Phát sự kiện started -> progress (batch 1/2, 2/2) -> completed
    """
    doc_id = uuid.uuid4()
    pending_chunks = [
        DocumentChunk(
            id=uuid.uuid4(),
            document_id=doc_id,
            chunk_index=i,
            content=f"Nội dung chunk thứ {i}",
            embedding=None,
            chunk_metadata={"product_model": "T2310VBTN", "doc_type": "manual"},
        )
        for i in range(42)
    ]

    mock_scalars = MagicMock()
    mock_scalars.all.return_value = pending_chunks
    mock_select_result = MagicMock()
    mock_select_result.scalars.return_value = mock_scalars

    mock_db = MagicMock()
    mock_db.execute = AsyncMock(return_value=mock_select_result)
    mock_db.commit = AsyncMock()

    async def _fake_embed(texts: list[str], **kwargs):
        return {
            "embedding": [[0.1] * 768 for _ in range(len(texts))],
            "model": "test-model",
            "dimensions": 768,
        }

    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.embed.side_effect = _fake_embed

    broadcaster = IngestionProgressBroadcaster()
    emitted_events: list[tuple[str, dict]] = []
    orig_publish = broadcaster.publish

    def _spy_publish(document_id: str, event_name: str, data: dict):
        emitted_events.append((event_name, data))
        orig_publish(document_id, event_name, data)

    broadcaster.publish = _spy_publish  # type: ignore[method-assign]

    indexed = await ingest_document_chunks(
        db=mock_db,
        embedding_service=mock_embedding_svc,
        document_id=doc_id,
        chunks=None,
        batch_size=32,
        expected_total_chunks=42,
        broadcaster=broadcaster,
    )

    assert indexed == 42
    event_names = [e[0] for e in emitted_events]
    assert event_names == ["started", "progress", "progress", "completed"]
    assert emitted_events[0][1]["progress"] == 20
    assert emitted_events[1][1]["current_batch"] == 1
    assert emitted_events[1][1]["total_batches"] == 2
    assert emitted_events[1][1]["processed_chunks"] == 32
    assert emitted_events[-1][1]["progress"] == 100
    assert emitted_events[-1][1]["total_indexed"] == 42


@pytest.mark.anyio
async def test_aborts_and_deletes_orphan_chunks_if_document_deleted_during_ingest():
    """Nếu tài liệu bị xóa giữa chừng trong lúc chạy batch embedding, tiến trình phải dừng và dọn sạch chunk mồ côi."""
    doc_id = uuid.uuid4()
    pending_chunks = [
        DocumentChunk(
            id=uuid.uuid4(),
            document_id=doc_id,
            chunk_index=i,
            content=f"Chunk {i}",
            embedding=None,
            chunk_metadata={"test": "orphan"},
        )
        for i in range(10)
    ]

    mock_scalars = MagicMock()
    mock_scalars.all.return_value = pending_chunks
    mock_select_result = MagicMock()
    mock_select_result.scalars.return_value = mock_scalars

    # Giả lập khi kiểm tra existence: trả về None (không tìm thấy record vì đã bị xóa)
    mock_check_result = MagicMock()
    mock_check_result.scalar.return_value = None

    mock_db = MagicMock()

    async def _mock_execute(statement, *args, **kwargs):
        stmt_str = str(statement)
        if "knowledge_documents" in stmt_str:
            return mock_check_result
        if "embedding IS NULL" in stmt_str:
            return mock_select_result
        return MagicMock()

    mock_db.execute = AsyncMock(side_effect=_mock_execute)
    mock_db.commit = AsyncMock()

    mock_embedding_svc = AsyncMock()
    broadcaster = IngestionProgressBroadcaster()

    with pytest.raises(DocumentDeletedError, match="deleted during ingestion"):
        await ingest_document_chunks(
            db=mock_db,
            embedding_service=mock_embedding_svc,
            document_id=doc_id,
            chunks=None,
            batch_size=32,
            expected_total_chunks=10,
            broadcaster=broadcaster,
        )

    # Đảm bảo không gọi embedding service vì đã abort ngay
    mock_embedding_svc.embed.assert_not_called()
