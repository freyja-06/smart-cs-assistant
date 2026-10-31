# ai-service/app/core/database.py
from app.config import get_settings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base


def _normalize_db_url(url: str) -> str:
    """Chuyển URL sang driver asyncpg (đã có sẵn trong requirements.txt)."""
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
    """Đảm bảo extension vector và bảng document_chunks tồn tại (gọi trong lifespan của main.py)."""
    from app.models.document_chunk import (  # noqa: F401  (import để đăng ký metadata)
        DocumentChunk,
    )

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
        await conn.run_sync(Base.metadata.create_all)

        # Bảng document_chunks có thể đã tồn tại từ trước (vd. do backend/TypeORM tạo
        # với schema khác: thiếu chunk_index, document_id NOT NULL, created_at không phải tz)
        # → đảm bảo các cột mà ai-service cần luôn có mặt (idempotent, không đụng schema cũ).
        await conn.execute(
            text(
                "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS chunk_index INTEGER NOT NULL DEFAULT 0;"
            )
        )
        await conn.execute(
            text("ALTER TABLE document_chunks ALTER COLUMN document_id DROP NOT NULL;")
        )
        await conn.execute(
            text(
                "ALTER TABLE document_chunks ALTER COLUMN created_at SET DATA TYPE TIMESTAMP WITH TIME ZONE;"
            )
        )


async def get_db_session():
    """Dependency FastAPI cung cấp AsyncSession — dùng qua Depends(get_db_session)."""
    async with AsyncSessionLocal() as session:
        yield session
