# ai-service/app/core/ingest_service.py
import asyncio
import json
import logging
import math
import uuid
from typing import Any, AsyncIterator

from app.config import FIXED_EMBEDDING_DIMENSION
from app.core.chunking_engine import DocumentContext, StructureAwareParentChildChunker
from app.core.database import AsyncSessionLocal
from app.core.dependencies import get_embedding_service
from app.core.document_parser import DocumentParseError, SurgicalDocumentParser
from app.core.exceptions import EmbeddingProviderError
from app.models.document_chunk import DocumentChunk
from app.schemas.request import IngestTriggerMetadata
from app.services.base import BaseEmbeddingService
from app.utils.file_path import resolve_upload_file_path
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

DEFAULT_INGEST_BATCH_SIZE = 32


class DocumentDeletedError(Exception):
    """Ném ra khi tài liệu bị xóa khỏi knowledge_documents trong lúc đang ingest."""

    pass


class IngestionProgressBroadcaster:
    """
    Quản lý tiến trình Ingestion và phát sự kiện SSE theo từng document_id.
    Hỗ trợ nhiều subscriber cùng lắng nghe một document_id và phát lại (replay)
    sự kiện gần nhất cho subscriber kết nối trễ.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}
        self._latest_state: dict[str, dict[str, Any]] = {}
        self._active_tasks: dict[str, asyncio.Task[Any]] = {}

    def publish(self, document_id: str, event_name: str, data: dict[str, Any]) -> None:
        doc_key = str(document_id)
        envelope = {"event": event_name, "data": data}
        if len(self._latest_state) >= 200 and doc_key not in self._latest_state:
            oldest_key = next(iter(self._latest_state))
            self._latest_state.pop(oldest_key, None)
        self._latest_state[doc_key] = envelope
        for queue in list(self._subscribers.get(doc_key, [])):
            queue.put_nowait(envelope)

    def get_latest(self, document_id: str) -> dict[str, Any] | None:
        return self._latest_state.get(str(document_id))

    async def subscribe(self, document_id: str) -> AsyncIterator[dict[str, Any]]:
        doc_key = str(document_id)
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers.setdefault(doc_key, []).append(queue)

        try:
            # Nếu đã có trạng thái trước đó (late subscriber), gửi ngay lập tức
            latest = self._latest_state.get(doc_key)
            if latest is not None:
                yield {
                    "event": latest["event"],
                    "data": json.dumps(latest["data"], ensure_ascii=False),
                }
                if latest["event"] in ("completed", "error"):
                    return

            while True:
                envelope = await queue.get()
                event_name = envelope["event"]
                payload = envelope["data"]
                yield {
                    "event": event_name,
                    "data": json.dumps(payload, ensure_ascii=False),
                }
                if event_name in ("completed", "error"):
                    break
        finally:
            subscribers = self._subscribers.get(doc_key, [])
            if queue in subscribers:
                subscribers.remove(queue)
            if not subscribers:
                self._subscribers.pop(doc_key, None)

    def register_task(self, document_id: str, task: asyncio.Task[Any]) -> None:
        doc_key = str(document_id)
        self._active_tasks[doc_key] = task
        task.add_done_callback(lambda _: self._active_tasks.pop(doc_key, None))


ingestion_broadcaster = IngestionProgressBroadcaster()


def _parse_document_id(document_id: str | uuid.UUID | None) -> uuid.UUID | None:
    """Chuyển document_id sang UUID trước khi gọi provider để tránh tốn lượt gọi khi dữ liệu sai."""
    if document_id is None:
        return None
    try:
        return uuid.UUID(str(document_id))
    except ValueError as exc:
        raise ValueError(
            f"Invalid document_id: {document_id!r} is not a valid UUID."
        ) from exc


def _validate_batch_vectors(
    batch_vectors: Any,
    expected_count: int,
    batch_index: int,
    expected_dim: int = FIXED_EMBEDDING_DIMENSION,
) -> list[list[float]]:
    """
    Kiểm tra tính toàn vẹn của danh sách vector trả về từ 1 mini-batch:
    1. Phải là một list.
    2. Số lượng vector phải khớp tuyệt đối với số lượng chunk trong batch.
    3. Từng vector phải có đúng 768 chiều.
    """
    if not isinstance(batch_vectors, list) or len(batch_vectors) != expected_count:
        actual_count = len(batch_vectors) if isinstance(batch_vectors, list) else 0
        raise EmbeddingProviderError(
            f"Embedding count mismatch in batch {batch_index}: "
            f"expected {expected_count} vectors, but received {actual_count}."
        )

    for vec_idx, vec in enumerate(batch_vectors):
        if not isinstance(vec, (list, tuple)) or len(vec) != expected_dim:
            actual_dim = len(vec) if isinstance(vec, (list, tuple)) else "non-sequence"
            raise EmbeddingProviderError(
                f"Invalid vector dimension in batch {batch_index}, index {vec_idx}: "
                f"expected {expected_dim} dimensions, but received {actual_dim}."
            )

    return batch_vectors


async def _embed_batch(
    embedding_service: BaseEmbeddingService,
    batch_texts: list[str],
    batch_idx: int,
    total_batches: int,
    doc_str: str,
) -> list[list[float]]:
    try:
        batch_result = await embedding_service.embed(batch_texts)
    except EmbeddingProviderError:
        raise
    except TimeoutError as exc:
        raise EmbeddingProviderError(
            f"Embedding provider timeout on batch {batch_idx + 1}/{total_batches}"
        ) from exc
    except Exception as exc:
        logger.error(
            "Embedding failed on batch %d/%d for document %s: %s",
            batch_idx + 1,
            total_batches,
            doc_str,
            exc,
        )
        raise EmbeddingProviderError(
            f"Embedding provider failed on batch {batch_idx + 1}/{total_batches}: {exc}"
        ) from exc

    raw_vectors = (
        batch_result.get("embedding") if isinstance(batch_result, dict) else None
    )
    return _validate_batch_vectors(
        batch_vectors=raw_vectors,
        expected_count=len(batch_texts),
        batch_index=batch_idx,
        expected_dim=FIXED_EMBEDDING_DIMENSION,
    )


async def _ensure_document_still_exists(
    db: AsyncSession,
    doc_str: str,
) -> None:
    """
    Kiểm tra tài liệu còn tồn tại trong knowledge_documents hay đã bị xóa.
    - Nếu bảng knowledge_documents không tồn tại (trong unit test / isolated dev): bỏ qua.
    - Nếu bảng tồn tại nhưng record không tìm thấy (res.scalar() is None): đã bị xóa.
    Dựa trên ON DELETE CASCADE ở cấp database: việc xóa document đã tự động cascade
    xóa các chunks liên quan trong database. Luồng worker chỉ cần abort với DocumentDeletedError.
    """
    try:
        check_stmt = text(
            "SELECT 1 FROM knowledge_documents WHERE id = :doc_id LIMIT 1"
        )
        res = await db.execute(check_stmt, {"doc_id": doc_str})
        if res.scalar() is None:
            raise DocumentDeletedError(
                f"Document {doc_str} was deleted during ingestion. Aborting."
            )
    except DocumentDeletedError:
        raise
    except Exception as exc:
        # Nếu lỗi là do bảng knowledge_documents không tồn tại (UndefinedTableError), cho phép chạy tiếp
        err_msg = str(exc).lower()
        if "does not exist" in err_msg or "undefinedtable" in err_msg:
            return
        raise


async def _ingest_pending_chunks(
    db: AsyncSession,
    embedding_service: BaseEmbeddingService,
    doc_uuid: uuid.UUID,
    batch_size: int,
    expected_total_chunks: int | None,
    broadcaster: IngestionProgressBroadcaster | None,
) -> int:
    doc_str = str(doc_uuid)
    stmt = (
        select(DocumentChunk)
        .where(
            DocumentChunk.document_id == doc_uuid,
            DocumentChunk.embedding.is_(None),
        )
        .order_by(DocumentChunk.chunk_index.asc())
    )
    raw_pending = list((await db.execute(stmt)).scalars().all())
    # Hệ thống không tạo vector embedding cho Parent Chunks thuần túy (chunk_type = 'parent')
    pending_rows = [
        row
        for row in raw_pending
        if not (
            row.chunk_metadata
            and isinstance(row.chunk_metadata, dict)
            and row.chunk_metadata.get("chunk_type") == "parent"
        )
    ]
    total_pending = len(pending_rows)
    total_chunks = expected_total_chunks or total_pending

    if total_pending == 0:
        if broadcaster:
            broadcaster.publish(
                doc_str,
                "completed",
                {
                    "document_id": doc_str,
                    "total_indexed": total_chunks,
                    "status": "completed",
                    "progress": 100,
                },
            )
        return 0

    total_batches = math.ceil(total_pending / batch_size)
    if broadcaster and not broadcaster.get_latest(doc_str):
        broadcaster.publish(
            doc_str,
            "started",
            {
                "document_id": doc_str,
                "total_chunks": total_chunks,
                "status": "processing",
                "progress": 20,
            },
        )

    processed_chunks = 0
    for batch_idx, start in enumerate(range(0, total_pending, batch_size)):
        await _ensure_document_still_exists(db, doc_str)

        batch_rows = pending_rows[start : start + batch_size]
        batch_texts = [row.content for row in batch_rows]
        validated_vectors = await _embed_batch(
            embedding_service=embedding_service,
            batch_texts=batch_texts,
            batch_idx=batch_idx,
            total_batches=total_batches,
            doc_str=doc_str,
        )

        for row_obj, vector in zip(batch_rows, validated_vectors, strict=True):
            row_obj.embedding = vector

        await db.commit()

        processed_chunks += len(batch_rows)
        current_batch = batch_idx + 1
        raw_progress = 20 + int(80 * (processed_chunks / max(total_chunks, 1)))
        batch_progress = min(99, max(20, raw_progress))

        if broadcaster:
            broadcaster.publish(
                doc_str,
                "progress",
                {
                    "document_id": doc_str,
                    "processed_chunks": processed_chunks,
                    "total_chunks": total_chunks,
                    "current_batch": current_batch,
                    "total_batches": total_batches,
                    "progress": batch_progress,
                },
            )

    if broadcaster:
        broadcaster.publish(
            doc_str,
            "completed",
            {
                "document_id": doc_str,
                "total_indexed": processed_chunks,
                "status": "completed",
                "progress": 100,
            },
        )

    logger.info(
        "Updated embeddings for pending document chunks",
        extra={
            "document_id": doc_str,
            "chunks_indexed": processed_chunks,
            "batches": total_batches,
        },
    )
    return processed_chunks


async def _ingest_direct_chunks(
    db: AsyncSession,
    embedding_service: BaseEmbeddingService,
    doc_uuid: uuid.UUID | None,
    chunks: list[dict[str, Any]],
    batch_size: int,
) -> int:
    if not chunks:
        return 0

    texts = [c["content"] for c in chunks]
    all_embeddings: list[list[float]] = []
    total_batches = (len(texts) + batch_size - 1) // batch_size

    for batch_idx, start in enumerate(range(0, len(texts), batch_size)):
        batch_texts = texts[start : start + batch_size]
        try:
            batch_result = await embedding_service.embed(batch_texts)
        except EmbeddingProviderError:
            raise
        except TimeoutError:
            raise
        except Exception as exc:
            raise EmbeddingProviderError(
                f"Embedding provider failed on batch {batch_idx + 1}/{total_batches}: {exc}"
            ) from exc

        raw_vectors = (
            batch_result.get("embedding") if isinstance(batch_result, dict) else None
        )
        validated_vectors = _validate_batch_vectors(
            batch_vectors=raw_vectors,
            expected_count=len(batch_texts),
            batch_index=batch_idx,
            expected_dim=FIXED_EMBEDDING_DIMENSION,
        )
        all_embeddings.extend(validated_vectors)

    # Trước khi nạp mới hoặc re-ingest cho document_id, xóa sạch các chunk cũ/lỗi
    # để chống trùng lặp dữ liệu vector và Full-Text Search.
    if doc_uuid is not None:
        await db.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == doc_uuid)
        )

    records = [
        DocumentChunk(
            document_id=doc_uuid,
            chunk_index=chunk_data.get("chunk_index", idx),
            content=chunk_data["content"],
            embedding=vector,
            chunk_metadata=dict(chunk_data.get("metadata") or {}),
        )
        for idx, (chunk_data, vector) in enumerate(
            zip(chunks, all_embeddings, strict=True)
        )
    ]

    db.add_all(records)
    await db.commit()
    return len(records)


async def ingest_document_chunks(
    db: AsyncSession,
    embedding_service: BaseEmbeddingService,
    document_id: str | uuid.UUID | None,
    chunks: list[dict[str, Any]] | None = None,
    batch_size: int = DEFAULT_INGEST_BATCH_SIZE,
    expected_total_chunks: int | None = None,
    broadcaster: IngestionProgressBroadcaster | None = None,
) -> int:
    """
    Hàm xử lý nhúng vector 768 chiều theo mini-batch (mặc định 32 chunks/lô).
    - Nếu `chunks` là None: kéo pending chunks từ DB và phát SSE.
    - Nếu `chunks` được truyền vào: tương thích ngược lưu trực tiếp mảng chunks.
    """
    doc_uuid = _parse_document_id(document_id)
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")

    if chunks is None:
        if doc_uuid is None:
            raise ValueError("document_id is required when pulling pending chunks")
        return await _ingest_pending_chunks(
            db=db,
            embedding_service=embedding_service,
            doc_uuid=doc_uuid,
            batch_size=batch_size,
            expected_total_chunks=expected_total_chunks,
            broadcaster=broadcaster,
        )

    return await _ingest_direct_chunks(
        db=db,
        embedding_service=embedding_service,
        doc_uuid=doc_uuid,
        chunks=chunks,
        batch_size=batch_size,
    )


async def _run_phase_a_parse_and_chunk(
    db: AsyncSession,
    doc_uuid: uuid.UUID,
    doc_str: str,
    file_path: str,
    metadata: IngestTriggerMetadata | None,
    batch_size: int,
    broadcaster: IngestionProgressBroadcaster,
) -> int:
    resolved = await asyncio.to_thread(resolve_upload_file_path, file_path)
    parser = SurgicalDocumentParser()
    prod_model = metadata.product_model if metadata else None
    blocks = await asyncio.to_thread(parser.parse, resolved, prod_model)

    doc_ctx = DocumentContext(
        document_id=doc_str,
        product_model=metadata.product_model if metadata else None,
        category=metadata.category if metadata else None,
        doc_type=metadata.doc_type if metadata else "manual",
        original_file_name=(
            metadata.file_name if (metadata and metadata.file_name) else resolved.name
        ),
    )
    chunker = StructureAwareParentChildChunker()
    chunk_records = chunker.build_chunks(blocks, doc_ctx)
    if not chunk_records:
        raise DocumentParseError("No chunks could be generated from document")

    # Kiểm tra tài liệu còn tồn tại trước khi dọn dẹp và lưu
    await _ensure_document_still_exists(db, doc_str)

    # Dọn dẹp chunks cũ của cùng document_id nếu có
    await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc_uuid))

    # Lưu toàn bộ chunk thô (embedding=None) vào DB
    db_chunks = [
        DocumentChunk(
            id=c.id,
            document_id=doc_uuid,
            chunk_index=c.chunk_index,
            content=c.embedding_input,
            embedding=None,
            chunk_metadata=c.metadata,
        )
        for c in chunk_records
    ]
    db.add_all(db_chunks)
    await _ensure_document_still_exists(db, doc_str)
    await db.commit()

    # Chỉ đếm các chunks cần nhúng vector (loại trừ parent chunks)
    searchable_chunks = [
        c for c in db_chunks if c.chunk_metadata.get("chunk_type") != "parent"
    ]
    total_chunks = len(searchable_chunks)
    broadcaster.publish(
        doc_str,
        "progress",
        {
            "document_id": doc_str,
            "processed_chunks": 0,
            "total_chunks": total_chunks,
            "current_batch": 0,
            "total_batches": math.ceil(total_chunks / batch_size),
            "progress": 20,
        },
    )
    return total_chunks


async def _sync_knowledge_doc_status(
    db: AsyncSession,
    doc_str: str,
    status: str,
    progress: int,
    err_msg: str | None = None,
) -> None:
    try:
        await db.execute(
            text("""
                UPDATE knowledge_documents
                SET status = :status,
                    progress = :progress,
                    error_message = :err_msg,
                    updated_at = NOW()
                WHERE id = :doc_id
                """),
            {
                "doc_id": doc_str,
                "status": status,
                "progress": progress,
                "err_msg": err_msg,
            },
        )
        await db.commit()
    except Exception:
        await db.rollback()


async def _cleanup_orphan_chunks(db: AsyncSession, doc_uuid: uuid.UUID) -> None:
    try:
        await db.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == doc_uuid)
        )
        await db.commit()
    except Exception:
        await db.rollback()


async def run_background_ingestion_job(
    document_id: str,
    total_chunks: int = 0,
    batch_size: int = DEFAULT_INGEST_BATCH_SIZE,
    embedding_service: BaseEmbeddingService | None = None,
    broadcaster: IngestionProgressBroadcaster = ingestion_broadcaster,
    file_path: str | None = None,
    metadata: IngestTriggerMetadata | None = None,
) -> None:
    """
    Background worker chạy bất đồng bộ sau khi POST /api/v1/ingest/trigger trả 202.
    - Pha A (nếu file_path được cung cấp): phân tích cấu trúc tài liệu qua SurgicalDocumentParser,
      phân đoạn qua StructureAwareParentChildChunker và lưu các chunk thô (embedding = None).
    - Pha B: nhúng vector 768 chiều theo từng lô mini-batch 32 chunks và phát SSE.
    - Tự mở AsyncSession riêng và đồng bộ trạng thái cuối cùng vào knowledge_documents nếu có.
    """
    svc = embedding_service or get_embedding_service()
    doc_uuid = _parse_document_id(document_id)
    doc_str = str(doc_uuid)

    async with AsyncSessionLocal() as db:
        try:
            if file_path:
                total_chunks = await _run_phase_a_parse_and_chunk(
                    db=db,
                    doc_uuid=doc_uuid,
                    doc_str=doc_str,
                    file_path=file_path,
                    metadata=metadata,
                    batch_size=batch_size,
                    broadcaster=broadcaster,
                )

            await ingest_document_chunks(
                db=db,
                embedding_service=svc,
                document_id=doc_uuid,
                chunks=None,
                batch_size=batch_size,
                expected_total_chunks=total_chunks,
                broadcaster=broadcaster,
            )
            await _sync_knowledge_doc_status(
                db, doc_str, status="completed", progress=100
            )
        except DocumentDeletedError as exc:
            await db.rollback()
            logger.warning(
                "Ingestion aborted because document was deleted: %s",
                exc,
            )
            await _cleanup_orphan_chunks(db, doc_uuid)
            broadcaster.publish(
                doc_str,
                "error",
                {
                    "document_id": doc_str,
                    "status": "failed",
                    "error": str(exc),
                    "progress": 0,
                },
            )
        except Exception as exc:
            await db.rollback()
            err_msg = str(exc)[:500]
            logger.error(
                "Background ingestion failed for document %s: %s",
                doc_str,
                err_msg,
            )
            broadcaster.publish(
                doc_str,
                "error",
                {
                    "document_id": doc_str,
                    "status": "failed",
                    "error": err_msg,
                    "progress": 0,
                },
            )
            await _sync_knowledge_doc_status(
                db, doc_str, status="failed", progress=0, err_msg=err_msg
            )


async def search_similar_chunks(
    db: AsyncSession,
    embedding_service: BaseEmbeddingService,
    query: str,
    product_model: str | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Tìm top_k chunks gần nhất bằng khoảng cách Cosine (<=>) trên pgvector."""
    result = await embedding_service.embed(query)
    raw_vectors = result.get("embedding") if isinstance(result, dict) else None
    validated = _validate_batch_vectors(
        batch_vectors=raw_vectors,
        expected_count=1,
        batch_index=0,
        expected_dim=FIXED_EMBEDDING_DIMENSION,
    )
    query_vec = validated[0]

    distance_expr = DocumentChunk.embedding.cosine_distance(query_vec).label("distance")
    stmt = select(DocumentChunk, distance_expr)
    if product_model:
        stmt = stmt.where(
            DocumentChunk.chunk_metadata["product_model"].astext == product_model
        )
    stmt = stmt.order_by(distance_expr.asc()).limit(top_k)

    rows = (await db.execute(stmt)).all()
    return [
        {
            "chunk_id": str(chunk.id),
            "document_id": str(chunk.document_id) if chunk.document_id else None,
            "content": chunk.content,
            "similarity_score": round(1.0 - float(distance), 4),
            "metadata": chunk.chunk_metadata,
        }
        for chunk, distance in rows
    ]
