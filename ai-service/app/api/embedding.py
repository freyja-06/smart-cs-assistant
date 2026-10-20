"""
POST /embedding — generate vector embeddings for text.

Used by backend to create embeddings for RAG / Vector DB storage.

This endpoint depends ONLY on the BaseEmbeddingService abstraction.
"""

from fastapi import APIRouter, Depends

from app.core.dependencies import get_embedding_service
from app.schemas.request import EmbeddingRequest
from app.schemas.response import EmbeddingResponse, ErrorResponse
from app.services.base import BaseEmbeddingService

router = APIRouter(tags=["Embedding"])


@router.post(
    "/embedding",
    response_model=EmbeddingResponse,
    responses={
        429: {"model": ErrorResponse, "description": "Rate limited"},
        502: {"model": ErrorResponse, "description": "LLM provider error"},
    },
    summary="Generate text embeddings",
    description="Create vector embeddings for one or more texts. Used for RAG / Vector DB.",
)
async def embedding(
    request: EmbeddingRequest,
    svc: BaseEmbeddingService = Depends(get_embedding_service),
) -> EmbeddingResponse:
    result = await svc.embed(text=request.text, model=request.model)
    return EmbeddingResponse(**result)
