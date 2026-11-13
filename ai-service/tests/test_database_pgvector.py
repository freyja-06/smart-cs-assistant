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

TEST_CONTENT = f"The refund policy for cancelled subscriptions allows prorated amounts [{uuid.uuid4()}]."


@pytest.fixture
async def db_session():
    """Cung cấp AsyncSession thật và đảm bảo dọn dẹp dữ liệu test trong teardown."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
            await session.execute(
                delete(DocumentChunk).where(DocumentChunk.content == TEST_CONTENT)
            )
            await session.commit()


async def _create_temp_document_if_needed(
    session,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """Nếu document_chunks.document_id đang là NOT NULL (do TypeORM tạo), tạo user + document tạm."""
    column_info_query = text(
        "SELECT is_nullable FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = 'document_chunks' "
        "AND column_name = 'document_id'"
    )
    is_nullable = (await session.execute(column_info_query)).scalar()

    if is_nullable == "NO":
        user_id = uuid.uuid4()
        doc_id = uuid.uuid4()
        await session.execute(
            text(
                "INSERT INTO users (id, email, password_hash, full_name, role) "
                "VALUES (:id, :email, 'hash', 'Test User', 'admin')"
            ),
            {"id": str(user_id), "email": f"pgvector-test-{user_id}@smartcs.local"},
        )
        await session.execute(
            text(
                "INSERT INTO knowledge_documents (id, doc_type, file_name, file_path, status, progress, uploaded_by) "
                "VALUES (:id, 'manual', 'test.pdf', '/tmp/test.pdf', 'completed', 100, :user_id)"
            ),
            {"id": str(doc_id), "user_id": str(user_id)},
        )
        await session.commit()
        return user_id, doc_id

    return None, None


@pytest.mark.anyio
async def test_pgvector_document_chunks_roundtrip(db_session):
    """Full DB round-trip: init extension → ingest vector → cosine search → guaranteed cleanup."""
    settings = get_settings()
    embedding_service = DeterministicLocalEmbeddingService(settings)

    await init_pgvector_and_tables()
    user_id, doc_id = await _create_temp_document_if_needed(db_session)

    try:
        indexed = await ingest_document_chunks(
            db=db_session,
            embedding_service=embedding_service,
            document_id=doc_id,
            chunks=[
                {
                    "chunk_index": 0,
                    "content": TEST_CONTENT,
                    "metadata": {"source": "db-integration-test"},
                },
            ],
        )
        assert indexed == 1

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
        await db_session.rollback()
        await db_session.execute(
            delete(DocumentChunk).where(DocumentChunk.content == TEST_CONTENT)
        )
        if doc_id is not None:
            await db_session.execute(
                text("DELETE FROM knowledge_documents WHERE id = :id"),
                {"id": str(doc_id)},
            )
        if user_id is not None:
            await db_session.execute(
                text("DELETE FROM users WHERE id = :id"),
                {"id": str(user_id)},
            )
        await db_session.commit()


def test_document_chunk_model_has_no_unresolved_foreign_keys():
    """Đảm bảo DocumentChunk không chứa ForeignKey ORM tham chiếu đến bảng không có trong Base.metadata (tránh NoReferencedTableError)."""
    from app.core.database import Base
    from app.models.document_chunk import DocumentChunk  # noqa: F401

    table = Base.metadata.tables["document_chunks"]
    # Không có foreign key nào làm ném NoReferencedTableError khi duyệt
    for fk in table.foreign_keys:
        _ = fk.column
