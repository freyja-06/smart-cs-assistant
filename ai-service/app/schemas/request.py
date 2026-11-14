"""
Request schemas — validated by FastAPI before reaching any endpoint.
"""

import uuid
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


class ChatRequest(BaseModel):
    """Body for POST /chat and POST /chat/stream."""

    message: str | None = Field(
        default=None,
        min_length=1,
        max_length=10_000,
        description="User message to send to AI",
        examples=["Explain what FastAPI is"],
    )
    query: str | None = Field(
        default=None,
        min_length=1,
        max_length=10_000,
        description="Alias for message, user query to send to AI",
        examples=["Explain what FastAPI is"],
    )
    history: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Optional list of past messages in the conversation",
    )
    conversation_id: str | None = Field(
        default=None,
        description="Optional conversation ID for multi-turn chat",
    )
    session_id: str | None = Field(
        default=None,
        description="Optional session ID for chat session tracking",
    )
    product_model: str | None = Field(
        default=None,
        description="Optional product model code (e.g. WM-DEMO, T2310VBTN)",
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

    @model_validator(mode="before")
    @classmethod
    def reconcile_message_and_query(cls, data: Any) -> Any:
        if isinstance(data, dict):
            msg = data.get("message")
            qry = data.get("query")
            if not msg and qry:
                data["message"] = qry
            elif not qry and msg:
                data["query"] = msg
            elif not msg and not qry:
                raise ValueError("Either 'message' or 'query' must be provided.")
        return data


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


class IngestTriggerMetadata(BaseModel):
    product_model: str | None = Field(default=None)
    category: str | None = Field(default=None)
    doc_type: str = Field(default="manual")
    file_name: str = Field(default="")


class IngestTriggerRequest(BaseModel):
    """Request body cho POST /api/v1/ingest/trigger."""

    document_id: str = Field(
        ...,
        description="UUID của tài liệu đã được lưu hoặc cần nạp",
    )
    total_chunks: int = Field(
        default=0,
        ge=0,
        description="Tổng số chunks cần nhúng vector của tài liệu (0 nếu do AI Service parse)",
    )
    file_path: str | None = Field(
        default=None,
        description="Đường dẫn hoặc tên file vật lý trong thư mục /app/uploads/",
    )
    metadata: IngestTriggerMetadata = Field(
        default_factory=IngestTriggerMetadata,
        description="Metadata cơ bản của tài liệu",
    )

    @field_validator("document_id")
    @classmethod
    def validate_trigger_doc_uuid(cls, value: str) -> str:
        try:
            return str(uuid.UUID(str(value)))
        except ValueError as exc:
            raise ValueError(f"document_id '{value}' is not a valid UUID") from exc
