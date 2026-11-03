# ai-service/app/api/ingest.py
from app.config import Settings, get_settings
from app.core.database import get_db_session
from app.core.dependencies import get_embedding_service
from app.core.ingest_service import ingest_document_chunks
from app.schemas.request import IngestRequest
from app.schemas.response import ErrorResponse, IngestResponse
from app.services.base import BaseEmbeddingService
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1", tags=["Ingestion"])


@router.post(
    "/ingest",
    response_model=IngestResponse,
    responses={
        502: {"model": ErrorResponse, "description": "Embedding provider error"},
        504: {"model": ErrorResponse, "description": "Embedding provider timeout"},
    },
    summary="Ingest document chunks",
    description=(
        "Nhúng vector 768 chiều theo mini-batch (mặc định 32 chunks/lô), "
        "kiểm tra toàn vẹn số lượng/số chiều vector và lưu vào bảng document_chunks (pgvector)."
    ),
)
async def ingest_chunks(
    request: IngestRequest,
    db: AsyncSession = Depends(get_db_session),
    embedding_service: BaseEmbeddingService = Depends(get_embedding_service),
    settings: Settings = Depends(get_settings),
) -> IngestResponse:
    chunks_payload = [
        {"chunk_index": c.chunk_index, "content": c.content, "metadata": c.metadata}
        for c in request.chunks
    ]
    count = await ingest_document_chunks(
        db=db,
        embedding_service=embedding_service,
        document_id=request.document_id,
        chunks=chunks_payload,
        batch_size=settings.ingest_batch_size,
    )
    return IngestResponse(document_id=request.document_id, chunks_indexed=count)
