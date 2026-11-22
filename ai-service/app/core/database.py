from app.config import get_settings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base


def _normalize_db_url(url: str) -> str:
    """Chuyển URL sang driver asyncpg."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://") and "+asyncpg" not in url:
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


_settings = get_settings()
DATABASE_URL = _normalize_db_url(_settings.database_url)

engine = create_async_engine(
    DATABASE_URL, pool_pre_ping=True, pool_size=5, max_overflow=10
)
AsyncSessionLocal = async_sessionmaker(
    engine, expire_on_commit=False, class_=AsyncSession
)
Base = declarative_base()


async def init_pgvector_and_tables() -> None:
    """
    Khởi tạo extension vector, bảng document_chunks và các chỉ mục/trigger phục vụ
    luồng Ingestion bất đồng bộ (embedding nullable) & Hybrid Search (fts + HNSW).
    """
    from app.models.document_chunk import DocumentChunk  # noqa: F401

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
        await conn.run_sync(Base.metadata.create_all)

        # 1. Đảm bảo cột chunk_index tồn tại
        has_chunk_index = (
            await conn.execute(
                text(
                    """
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'document_chunks'
                      AND column_name = 'chunk_index'
                    """
                )
            )
        ).scalar()

        if not has_chunk_index:
            await conn.execute(
                text(
                    "ALTER TABLE document_chunks "
                    "ADD COLUMN chunk_index INTEGER NOT NULL DEFAULT 0;"
                )
            )

        # 2. Cho phép cột embedding nhận NULL (phục vụ lưu chunk thô từ Backend)
        await conn.execute(
            text("ALTER TABLE document_chunks " "ALTER COLUMN embedding DROP NOT NULL;")
        )

        # 3. Bổ sung cột fts (tsvector) và Trigger tự động cập nhật
        await conn.execute(
            text(
                "ALTER TABLE document_chunks " "ADD COLUMN IF NOT EXISTS fts tsvector;"
            )
        )
        await conn.execute(
            text(
                """
                UPDATE document_chunks
                SET fts = to_tsvector('simple', coalesce(content, ''))
                WHERE fts IS NULL;
                """
            )
        )
        await conn.execute(
            text(
                """
                CREATE OR REPLACE FUNCTION public.document_chunks_fts_trigger_fn()
                RETURNS trigger AS $$
                BEGIN
                  NEW.fts := to_tsvector('simple', coalesce(NEW.content, ''));
                  RETURN NEW;
                END
                $$ LANGUAGE plpgsql;
                """
            )
        )
        # asyncpg chỉ hỗ trợ 1 statement per prepared statement → phải tách riêng
        await conn.execute(
            text(
                "DROP TRIGGER IF EXISTS trg_document_chunks_fts ON public.document_chunks;"
            )
        )
        await conn.execute(
            text(
                """
                CREATE TRIGGER trg_document_chunks_fts
                BEFORE INSERT OR UPDATE OF content
                ON public.document_chunks
                FOR EACH ROW
                EXECUTE FUNCTION public.document_chunks_fts_trigger_fn();
                """
            )
        )

        # 4. Tạo các chỉ mục GIN, HNSW và Partial Index
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_document_chunks_fts "
                "ON document_chunks USING gin(fts);"
            )
        )
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_document_chunks_metadata_gin "
                "ON document_chunks USING gin(metadata);"
            )
        )
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding_hnsw "
                "ON document_chunks USING hnsw (embedding vector_cosine_ops) "
                "WITH (m = 16, ef_construction = 64);"
            )
        )
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_document_chunks_pending_embed "
                "ON document_chunks (document_id, chunk_index) "
                "WHERE embedding IS NULL;"
            )
        )

        # 5. Đảm bảo ràng buộc Foreign Key ON DELETE CASCADE tới knowledge_documents
        has_knowledge_docs = (
            await conn.execute(
                text(
                    """
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_name = 'knowledge_documents'
                """
                )
            )
        ).scalar()

        if has_knowledge_docs:
            has_fk = (
                await conn.execute(
                    text(
                        """
                    SELECT 1
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.referential_constraints rc
                      ON tc.constraint_name = rc.constraint_name
                     AND tc.constraint_schema = rc.constraint_schema
                    JOIN information_schema.key_column_usage kcu
                      ON tc.constraint_name = kcu.constraint_name
                     AND tc.constraint_schema = kcu.constraint_schema
                    JOIN information_schema.constraint_column_usage ccu
                      ON tc.constraint_name = ccu.constraint_name
                     AND tc.constraint_schema = ccu.constraint_schema
                    WHERE tc.table_schema = 'public'
                      AND tc.table_name = 'document_chunks'
                      AND tc.constraint_type = 'FOREIGN KEY'
                      AND kcu.column_name = 'document_id'
                      AND ccu.table_schema = 'public'
                      AND ccu.table_name = 'knowledge_documents'
                      AND ccu.column_name = 'id'
                      AND rc.delete_rule = 'CASCADE'
                    """
                    )
                )
            ).scalar()

            if not has_fk:
                # Tìm FK hiện tại trên cột document_id nếu có mà chưa phải CASCADE
                fk_name = (
                    await conn.execute(
                        text(
                            """
                        SELECT tc.constraint_name
                        FROM information_schema.table_constraints tc
                        JOIN information_schema.key_column_usage kcu
                          ON tc.constraint_name = kcu.constraint_name
                         AND tc.table_schema = kcu.table_schema
                        WHERE tc.table_schema = 'public'
                          AND tc.table_name = 'document_chunks'
                          AND tc.constraint_type = 'FOREIGN KEY'
                          AND kcu.column_name = 'document_id'
                        LIMIT 1
                        """
                        )
                    )
                ).scalar()

                if fk_name:
                    await conn.execute(
                        text(
                            f'ALTER TABLE document_chunks DROP CONSTRAINT "{fk_name}";'
                        )
                    )

                # Existing chunks may predate the FK; remove only rows that
                # cannot be attached to a knowledge document before adding it.
                await conn.execute(
                    text(
                        """
                    DELETE FROM document_chunks chunks
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM knowledge_documents documents
                        WHERE documents.id = chunks.document_id
                    );
                    """
                    )
                )

                await conn.execute(
                    text(
                        """
                    ALTER TABLE document_chunks
                    ADD CONSTRAINT "fk_document_chunks_knowledge_documents_cascade"
                    FOREIGN KEY (document_id)
                    REFERENCES knowledge_documents(id)
                    ON DELETE CASCADE;
                    """
                    )
                )


async def get_db_session():
    """Dependency FastAPI cung cấp AsyncSession — dùng qua Depends(get_db_session)."""
    async with AsyncSessionLocal() as session:
        yield session
