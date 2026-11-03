# ai-service/app/core/ingest_service.py
import logging
import uuid
from typing import Any

from app.config import FIXED_EMBEDDING_DIMENSION
from app.core.exceptions import EmbeddingProviderError
from app.models.document_chunk import DocumentChunk
from app.services.base import BaseEmbeddingService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

DEFAULT_INGEST_BATCH_SIZE = 32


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


async def ingest_document_chunks(
    db: AsyncSession,
    embedding_service: BaseEmbeddingService,
    document_id: str | uuid.UUID | None,
    chunks: list[dict[str, Any]],
    batch_size: int = DEFAULT_INGEST_BATCH_SIZE,
) -> int:
    """
    Nhúng vector 768 chiều theo mini-batch (mặc định 32 chunks/batch)
    và lưu nguyên tử (all-or-nothing) vào bảng document_chunks.
    """
    doc_uuid = _parse_document_id(document_id)

    if not chunks:
        return 0

    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")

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
            logger.error(
                "Embedding failed on batch %d/%d: %s",
                batch_idx + 1,
                total_batches,
                exc,
            )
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

    # Chốt chặn cuối cùng trên toàn bộ danh sách trước khi khởi tạo ORM records
    if len(all_embeddings) != len(chunks):
        raise EmbeddingProviderError(
            f"Total embedding count mismatch: expected {len(chunks)} vectors, "
            f"but accumulated {len(all_embeddings)}."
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

    logger.info(
        "Ingested document chunks successfully",
        extra={
            "document_id": str(doc_uuid) if doc_uuid else None,
            "chunks_indexed": len(records),
            "batches": total_batches,
        },
    )
    return len(records)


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
