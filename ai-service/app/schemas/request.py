"""
Request schemas — validated by FastAPI before reaching any endpoint.
"""

import uuid
from typing import Any

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    """Body for POST /chat and POST /chat/stream."""

    message: str = Field(
        ...,
        min_length=1,
        max_length=10_000,
        description="User message to send to AI",
        examples=["Explain what FastAPI is"],
    )
    conversation_id: str | None = Field(
        default=None,
        description="Optional conversation ID for multi-turn chat",
    )
    model: str | None = Field(
        default=None,
        description="Override the default LLM model",
    )
    temperature: float | None = Field(
        default=None,
        ge=0.0,
        le=2.0,
        description="Override the default temperature",
    )


class EmbeddingRequest(BaseModel):
    """Body for POST /embedding."""

    text: str | list[str] = Field(
        ...,
        description="Text or list of texts to embed",
        examples=["FastAPI is a modern web framework"],
    )
    model: str | None = Field(
        default=None,
        description="Override the default embedding model",
    )


class ChunkItem(BaseModel):
    chunk_index: int = Field(
        default=0,
        ge=0,
        description="Thứ tự chunk trong tài liệu (bắt đầu từ 0)",
    )
    content: str = Field(
        ...,
        min_length=1,
        description="Nội dung văn bản của chunk",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="6 trường metadata: product_model, category, doc_type, page_number, file_name, section_title",
    )


class IngestRequest(BaseModel):
    document_id: str | None = Field(
        default=None,
        description="UUID của bản ghi knowledge_documents bên Backend",
    )
    chunks: list[ChunkItem] = Field(
        default_factory=list,
        description="Danh sách các chunks cần nhúng vector và lưu DB",
    )

    @field_validator("document_id")
    @classmethod
    def validate_document_uuid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return str(uuid.UUID(str(value)))
        except ValueError as exc:
            raise ValueError(f"document_id '{value}' is not a valid UUID") from exc
