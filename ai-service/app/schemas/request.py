"""
Request schemas — validated by FastAPI before reaching any endpoint.
"""

from pydantic import BaseModel, Field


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
