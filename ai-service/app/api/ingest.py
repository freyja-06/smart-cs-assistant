# ai-service/app/api/ingest.py
import asyncio
import uuid

from app.config import Settings, get_settings
from app.core.database import get_db_session
from app.core.dependencies import get_embedding_service
from app.core.ingest_service import (
    ingest_document_chunks,
    ingestion_broadcaster,
    run_background_ingestion_job,
)
from app.schemas.request import IngestRequest, IngestTriggerRequest
from app.schemas.response import (
    ErrorResponse,
    IngestResponse,
    IngestTriggerResponse,
)
from app.services.base import BaseEmbeddingService
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

router = APIRouter(prefix="/api/v1", tags=["Ingestion"])


@router.post(
    "/ingest/trigger",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=IngestTriggerResponse,
    summary="Trigger async embedding ingestion for pre-saved chunks",
    description=(
        "Nhận metadata thông báo từ Backend sau khi các chunk thô (embedding=NULL) "
        "đã được lưu vào bảng document_chunks. Kích hoạt background task nhúng vector "
        "theo lô 32 chunks và phát tiến trình qua SSE."
    ),
)
async def trigger_ingestion(
    request: IngestTriggerRequest,
    embedding_service: BaseEmbeddingService = Depends(get_embedding_service),
    settings: Settings = Depends(get_settings),
) -> IngestTriggerResponse:
    doc_id = request.document_id
    init_progress = 10 if request.file_path else 20
    ingestion_broadcaster.publish(
        doc_id,
        "started",
        {
            "document_id": doc_id,
            "total_chunks": request.total_chunks,
            "status": "processing",
            "progress": init_progress,
        },
    )

    task = asyncio.create_task(
        run_background_ingestion_job(
            document_id=doc_id,
            total_chunks=request.total_chunks,
            batch_size=settings.ingest_batch_size,
            embedding_service=embedding_service,
            broadcaster=ingestion_broadcaster,
            file_path=request.file_path,
            metadata=request.metadata,
        )
    )
    ingestion_broadcaster.register_task(doc_id, task)

    return IngestTriggerResponse(
        status="accepted",
        message="Ingestion job started in background",
        document_id=doc_id,
        stream_url=f"/api/v1/ingest/stream/{doc_id}",
    )


@router.get(
    "/ingest/stream/{document_id}",
    summary="SSE stream of document ingestion progress",
    description=(
        "Phát sự kiện Server-Sent Events (started, progress, completed, error) "
        "theo từng mini-batch 32 chunks."
    ),
)
async def stream_ingestion_progress(document_id: str) -> EventSourceResponse:
    try:
        doc_id = str(uuid.UUID(str(document_id)))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"document_id '{document_id}' is not a valid UUID",
        ) from exc

    return EventSourceResponse(ingestion_broadcaster.subscribe(doc_id))


@router.post(
    "/ingest",
    response_model=IngestResponse,
    responses={
        502: {"model": ErrorResponse, "description": "Embedding provider error"},
        504: {"model": ErrorResponse, "description": "Embedding provider timeout"},
    },
    summary="Ingest document chunks (direct batch endpoint)",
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
