import uuid
from datetime import datetime, timezone

from app.config import FIXED_EMBEDDING_DIMENSION
from app.core.database import Base
from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, DateTime, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID

EMBEDDING_DIM = FIXED_EMBEDDING_DIMENSION


def _utc_now_naive() -> datetime:
    """Trả về UTC datetime (naive) tương thích với TIMESTAMP WITHOUT TIME ZONE của TypeORM."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Khóa ngoại ON DELETE CASCADE tới knowledge_documents được quản lý ở cấp database (PostgreSQL/TypeORM).
    # Không khai báo ForeignKey("knowledge_documents.id") ở cấp ORM Python vì bảng knowledge_documents
    # thuộc quyền sở hữu của Backend và không được định nghĩa trong SQLAlchemy Base metadata.
    document_id = Column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
    )
    chunk_index = Column(Integer, nullable=False, default=0, server_default=text("0"))
    content = Column(Text, nullable=False)
    # Cho phép NULL khi Backend vừa tách chunk thô nhưng AI Service chưa nhúng vector
    embedding = Column(Vector(EMBEDDING_DIM), nullable=True)
    # Cột Full-Text Search tsvector phục vụ Keyword & Hybrid Search (RRF)
    fts = Column(TSVECTOR, nullable=True)
    chunk_metadata = Column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at = Column(
        DateTime(timezone=False),
        nullable=False,
        default=_utc_now_naive,
        server_default=func.now(),
    )
