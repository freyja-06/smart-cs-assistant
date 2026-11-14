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


@pytest.mark.anyio
async def test_trigger_with_file_path_runs_parse_and_chunk(tmp_path):
    from app.core.ingest_service import (
        IngestionProgressBroadcaster,
        run_background_ingestion_job,
    )
    from app.schemas.request import IngestTriggerMetadata

    doc_id = str(uuid.uuid4())
    dummy_pdf = tmp_path / "dummy.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 empty")

    mock_embedding_svc = AsyncMock()
    broadcaster = IngestionProgressBroadcaster()
    emitted = []
    broadcaster.publish = lambda d, ev, data: emitted.append((ev, data))

    await run_background_ingestion_job(
        document_id=doc_id,
        total_chunks=0,
        batch_size=32,
        embedding_service=mock_embedding_svc,
        broadcaster=broadcaster,
        file_path=str(dummy_pdf),
        metadata=IngestTriggerMetadata(
            product_model="T2310VBTN", doc_type="manual", file_name="dummy.pdf"
        ),
    )

    # Phải bắt lỗi (scanned/invalid) và phát sự kiện error (hoặc completed nếu file hợp lệ)
    assert any(ev[0] in ("error", "completed") for ev in emitted)


@pytest.mark.anyio
async def test_trigger_with_valid_pdf_runs_full_pipeline(monkeypatch, tmp_path):
    import shutil
    from pathlib import Path

    from app.config import get_settings
    from app.core.ingest_service import (
        IngestionProgressBroadcaster,
        run_background_ingestion_job,
    )
    from app.models.document_chunk import DocumentChunk
    from app.schemas.request import IngestTriggerMetadata

    fixture_pdf = (
        Path(__file__).resolve().parent.parent.parent
        / "backend"
        / "src"
        / "modules"
        / "documents"
        / "__fixtures__"
        / "two-pages.pdf"
    )
    if not fixture_pdf.exists():
        pytest.skip("Fixture two-pages.pdf not found")

    test_pdf = tmp_path / "two-pages.pdf"
    shutil.copyfile(fixture_pdf, test_pdf)
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))

    doc_id = str(uuid.uuid4())

    # Mock AsyncSessionLocal and database calls
    saved_chunks: list[DocumentChunk] = []

    mock_db = MagicMock()

    async def _mock_execute(statement, *args, **kwargs):
        stmt_str = str(statement)
        if "DELETE FROM document_chunks" in stmt_str:
            saved_chunks.clear()
            return MagicMock()
        if "embedding IS NULL" in stmt_str:
            mock_res = MagicMock()
            mock_scalars = MagicMock()
            # Trả về các chunk vừa add
            mock_scalars.all.return_value = list(saved_chunks)
            mock_res.scalars.return_value = mock_scalars
            return mock_res
        if "knowledge_documents" in stmt_str:
            mock_res = MagicMock()
            mock_res.scalar.return_value = "exists"
            return mock_res
        return MagicMock()

    def _mock_add_all(instances):
        saved_chunks.extend(instances)

    mock_db.execute = AsyncMock(side_effect=_mock_execute)
    mock_db.commit = AsyncMock()
    mock_db.rollback = AsyncMock()
    mock_db.add_all = MagicMock(side_effect=_mock_add_all)

    # Mock AsyncSessionLocal context manager
    class MockSessionCtx:
        async def __aenter__(self):
            return mock_db

        async def __aexit__(self, *args):
            pass

    monkeypatch.setattr(
        "app.core.ingest_service.AsyncSessionLocal", lambda: MockSessionCtx()
    )

    async def _fake_embed(texts: list[str], **kwargs):
        return {
            "embedding": [[0.1] * 768 for _ in range(len(texts))],
            "model": "test-model",
            "dimensions": 768,
        }

    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.embed.side_effect = _fake_embed

    broadcaster = IngestionProgressBroadcaster()
    emitted = []
    broadcaster.publish = lambda d, ev, data: emitted.append((ev, data))

    # Mô phỏng sự kiện started do trigger endpoint phát trước khi giao worker
    broadcaster.publish(
        doc_id,
        "started",
        {
            "document_id": doc_id,
            "total_chunks": 0,
            "status": "processing",
            "progress": 10,
        },
    )

    await run_background_ingestion_job(
        document_id=doc_id,
        total_chunks=0,
        batch_size=32,
        embedding_service=mock_embedding_svc,
        broadcaster=broadcaster,
        file_path="two-pages.pdf",
        metadata=IngestTriggerMetadata(
            product_model="T2310VBTN", doc_type="manual", file_name="two-pages.pdf"
        ),
    )

    # Phải có sự kiện started (10), progress (20), completed (100)
    event_names = [ev[0] for ev in emitted]
    assert "started" in event_names
    assert "completed" in event_names
    assert len(saved_chunks) > 0
    searchable_saved = [
        c for c in saved_chunks if c.chunk_metadata.get("chunk_type") != "parent"
    ]
    parent_saved = [
        c for c in saved_chunks if c.chunk_metadata.get("chunk_type") == "parent"
    ]
    assert len(searchable_saved) > 0
    assert all(c.embedding is not None for c in searchable_saved)
    assert all(c.embedding is None for c in parent_saved)


@pytest.mark.anyio
async def test_trigger_document_deleted_during_pha_a_cleans_up_and_aborts(
    monkeypatch, tmp_path
):
    import shutil
    from pathlib import Path

    from app.config import get_settings
    from app.core.ingest_service import (
        IngestionProgressBroadcaster,
        run_background_ingestion_job,
    )
    from app.schemas.request import IngestTriggerMetadata

    fixture_pdf = (
        Path(__file__).resolve().parent.parent.parent
        / "backend"
        / "src"
        / "modules"
        / "documents"
        / "__fixtures__"
        / "two-pages.pdf"
    )
    if not fixture_pdf.exists():
        pytest.skip("Fixture two-pages.pdf not found")

    test_pdf = tmp_path / "two-pages.pdf"
    shutil.copyfile(fixture_pdf, test_pdf)
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))

    doc_id = str(uuid.uuid4())
    mock_db = MagicMock()

    # Giả lập knowledge_documents trả về None (tài liệu đã bị xóa)
    mock_res = MagicMock()
    mock_res.scalar.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_res)
    mock_db.commit = AsyncMock()
    mock_db.rollback = AsyncMock()
    mock_db.add_all = MagicMock()

    class MockSessionCtx:
        async def __aenter__(self):
            return mock_db

        async def __aexit__(self, *args):
            pass

    monkeypatch.setattr(
        "app.core.ingest_service.AsyncSessionLocal", lambda: MockSessionCtx()
    )

    mock_embedding_svc = AsyncMock()
    broadcaster = IngestionProgressBroadcaster()
    emitted = []
    broadcaster.publish = lambda d, ev, data: emitted.append((ev, data))

    await run_background_ingestion_job(
        document_id=doc_id,
        total_chunks=0,
        batch_size=32,
        embedding_service=mock_embedding_svc,
        broadcaster=broadcaster,
        file_path="two-pages.pdf",
        metadata=IngestTriggerMetadata(
            product_model="T2310VBTN", doc_type="manual", file_name="two-pages.pdf"
        ),
    )

    # Đảm bảo phát sự kiện error với status failed và không gọi embed
    error_events = [ev for ev in emitted if ev[0] == "error"]
    assert len(error_events) > 0
    assert "deleted during ingestion" in error_events[0][1]["error"]
    mock_embedding_svc.embed.assert_not_called()
