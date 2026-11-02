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
    Khởi tạo extension vector và đảm bảo bảng document_chunks tồn tại.
    Không thực hiện ALTER COLUMN phá vỡ schema chung của Backend TypeORM.
    """
    from app.models.document_chunk import DocumentChunk  # noqa: F401

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
        await conn.run_sync(Base.metadata.create_all)

        # Kiểm tra thông tin cột trước khi thêm chunk_index (nếu bảng được tạo bởi TypeORM bản cũ)
        has_chunk_index = (await conn.execute(text("""
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'document_chunks'
                      AND column_name = 'chunk_index'
                    """))).scalar()

        if not has_chunk_index:
            await conn.execute(
                text(
                    "ALTER TABLE document_chunks "
                    "ADD COLUMN chunk_index INTEGER NOT NULL DEFAULT 0;"
                )
            )


async def get_db_session():
    """Dependency FastAPI cung cấp AsyncSession — dùng qua Depends(get_db_session)."""
    async with AsyncSessionLocal() as session:
        yield session
