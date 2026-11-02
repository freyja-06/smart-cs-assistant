# ai-service/tests/test_database_pgvector.py
"""
Integration tests cho AI Service ↔ PostgreSQL (pgvector).

Verify:
1. init_pgvector_and_tables() khởi tạo extension `vector` + bảng `document_chunks`.
2. ingest_document_chunks() sinh vector (768) và lưu vào document_chunks.
3. search_similar_chunks() tìm top_k chunks gần nhất bằng cosine distance (<=>) trên pgvector.

Yêu cầu: PostgreSQL + pgvector đang chạy tại DATABASE_URL trong ai-service/.env
        (thường là container docker-compose: localhost:5432 / smart_cs_db).
"""

import uuid

import pytest
from app.config import get_settings
from app.core.database import AsyncSessionLocal, init_pgvector_and_tables
from app.core.ingest_service import ingest_document_chunks, search_similar_chunks
from app.models.document_chunk import DocumentChunk
from app.services.embedding import DeterministicLocalEmbeddingService
from sqlalchemy import delete, text

pytestmark = pytest.mark.anyio

TEST_CONTENT = "The refund policy for cancelled subscriptions allows prorated amounts."


@pytest.fixture
async def db_session():
    """Cung cấp AsyncSession thật từ engine (asyncpg → PostgreSQL / pgvector)."""
    async with AsyncSessionLocal() as session:
        yield session


async def _create_parent_document_if_needed(db_session) -> uuid.UUID | None:
    """Tạo knowledge_documents cha nếu schema yêu cầu document_id NOT NULL.

    Bảng do backend (TypeORM) tạo có FK bắt buộc; bảng do ai-service tự tạo
    (CI) cho phép document_id NULL.
    """
    is_nullable = (await db_session.execute(text("""
                SELECT is_nullable
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = 'document_chunks'
                  AND column_name = 'document_id'
                """))).scalar()

    if is_nullable != "NO":
        return None

    uploaded_by = (
        await db_session.execute(text("SELECT id FROM users LIMIT 1"))
    ).scalar()
    if uploaded_by is None:
        raise RuntimeError(
            "Schema yêu cầu document_id NOT NULL nhưng bảng users chưa có "
            "bản ghi nào để làm uploaded_by."
        )

    document_id = uuid.uuid4()
    await db_session.execute(
        text("""
            INSERT INTO knowledge_documents
                (id, doc_type, file_name, file_path, uploaded_by)
            VALUES (:id, 'other', :file_name, :file_path, :uploaded_by)
            """),
        {
            "id": document_id,
            "file_name": "db-integration-test.pdf",
            "file_path": "/tmp/db-integration-test.pdf",
            "uploaded_by": uploaded_by,
        },
    )
    await db_session.commit()
    return document_id


@pytest.mark.anyio
async def test_pgvector_document_chunks_roundtrip(db_session):
    """Full DB round-trip: init extension → ingest vector → cosine search → cleanup."""
    settings = get_settings()
    embedding_service = DeterministicLocalEmbeddingService(settings)

    # 1. Đảm bảo extension `vector` + bảng `document_chunks` tồn tại.
    await init_pgvector_and_tables()
    document_id = await _create_parent_document_if_needed(db_session)

    try:
        # 2. Ingest 1 chunk → sinh vector 768 chiều → lưu vào document_chunks.
        indexed = await ingest_document_chunks(
            db=db_session,
            embedding_service=embedding_service,
            document_id=document_id,
            chunks=[
                {
                    "chunk_index": 0,
                    "content": TEST_CONTENT,
                    "metadata": {"source": "db-integration-test"},
                },
            ],
        )
        assert indexed == 1

        # 3. Tìm kiếm tương tự: query trùng content → vector giống nhau
        #    → distance ≈ 0.
        results = await search_similar_chunks(
            db=db_session,
            embedding_service=embedding_service,
            query=TEST_CONTENT,
            top_k=3,
        )
        assert len(results) >= 1
        top = results[0]
        assert top["content"] == TEST_CONTENT
        assert top["similarity_score"] == 1.0
    finally:
        # 4. Cleanup dữ liệu test.
        await db_session.execute(
            delete(DocumentChunk).where(DocumentChunk.content == TEST_CONTENT)
        )
        if document_id is not None:
            await db_session.execute(
                text("DELETE FROM knowledge_documents WHERE id = :id"),
                {"id": document_id},
            )
        await db_session.commit()
