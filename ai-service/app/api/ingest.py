# ai-service/app/api/ingest.py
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
        502: {"model": ErrorResponse, "description": "Embedding provider error"}
    },
    summary="Ingest document chunks",
    description="Nhúng vector 768 chiều cho các chunk và lưu vào bảng document_chunks (pgvector).",
)
async def ingest_chunks(
    request: IngestRequest,
    db: AsyncSession = Depends(get_db_session),
    embedding_service: BaseEmbeddingService = Depends(get_embedding_service),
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
    )
    return IngestResponse(
        document_id=str(request.document_id) if request.document_id else None,
        chunks_indexed=count,
    )
