# ai-service/app/core/ingest_service.py
import uuid
from typing import Any

from app.models.document_chunk import DocumentChunk
from app.services.base import BaseEmbeddingService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def ingest_document_chunks(
    db: AsyncSession,
    embedding_service: BaseEmbeddingService,
    document_id: str | uuid.UUID | None,
    chunks: list[dict[str, Any]],
) -> int:
    """Nhúng vector 768 chiều cho từng chunk (qua BaseEmbeddingService đã inject) và lưu vào document_chunks."""
    if not chunks:
        return 0

    texts = [c["content"] for c in chunks]
    result = await embedding_service.embed(texts)
    embeddings = result["embedding"]

    doc_uuid = uuid.UUID(str(document_id)) if document_id else None

    records = [
        DocumentChunk(
            document_id=doc_uuid,
            chunk_index=chunk_data.get("chunk_index", idx),
            content=chunk_data["content"],
            embedding=vector,
            chunk_metadata=chunk_data.get("metadata", {}),
        )
        for idx, (chunk_data, vector) in enumerate(zip(chunks, embeddings))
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
