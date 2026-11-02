import uuid
from typing import Any

from app.core.exceptions import EmbeddingProviderError
from app.models.document_chunk import DocumentChunk
from app.services.base import BaseEmbeddingService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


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


async def ingest_document_chunks(
    db: AsyncSession,
    embedding_service: BaseEmbeddingService,
    document_id: str | uuid.UUID | None,
    chunks: list[dict[str, Any]],
) -> int:
    """Nhúng vector 768 chiều cho từng chunk và lưu vào document_chunks."""
    doc_uuid = _parse_document_id(document_id)

    if not chunks:
        return 0

    texts = [c["content"] for c in chunks]
    try:
        result = await embedding_service.embed(texts)
    except EmbeddingProviderError:
        raise
    except TimeoutError:
        raise
    except Exception as exc:
        raise EmbeddingProviderError(
            f"Failed to generate embeddings during ingestion: {exc}"
        ) from exc

    embeddings = result.get("embedding") if isinstance(result, dict) else None
    if not isinstance(embeddings, list) or len(embeddings) != len(chunks):
        actual_count = len(embeddings) if isinstance(embeddings, list) else 0
        raise EmbeddingProviderError(
            f"Embedding count mismatch: expected {len(chunks)} vectors "
            f"for {len(chunks)} chunks, but received {actual_count}."
        )

    records = [
        DocumentChunk(
            document_id=doc_uuid,
            chunk_index=chunk_data.get("chunk_index", idx),
            content=chunk_data["content"],
            embedding=vector,
            chunk_metadata=chunk_data.get("metadata", {}),
        )
        for idx, (chunk_data, vector) in enumerate(zip(chunks, embeddings, strict=True))
    ]

    db.add_all(records)
    await db.commit()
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
    query_vec = result["embedding"][0]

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
