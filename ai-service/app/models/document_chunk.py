# ai-service/app/models/document_chunk.py
import uuid
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, DateTime, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.core.database import Base

EMBEDDING_DIM = 768


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Không khai báo ForeignKey cứng để ai-service chạy độc lập khi test trước khi
    # Backend tạo bảng knowledge_documents, nhưng vẫn tương thích với cột document_id UUID.
    document_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    chunk_index = Column(Integer, nullable=False, default=0)
    content = Column(Text, nullable=False)
    embedding = Column(Vector(EMBEDDING_DIM), nullable=False)
    chunk_metadata = Column("metadata", JSONB, nullable=False, default=dict)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
