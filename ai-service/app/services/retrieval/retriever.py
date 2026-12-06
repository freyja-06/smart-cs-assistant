"""Parallel retrieval with concurrency cap, timeout, and failure isolation."""

import asyncio
import logging
from typing import Any, Callable

from app.config import PipelineTuningSettings
from app.core.database import AsyncSessionLocal
from app.core.hybrid_search import execute_hybrid_rrf_search
from app.services.base import BaseEmbeddingService
from app.services.evidence.evidence_validator import compute_effective_min_rrf
from app.services.orchestration.state import RetrievalRequest
from app.services.retrieval.reranker import rerank_candidates
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class RetrievalBatchOutcome(BaseModel):
    results: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    errors: dict[str, str] = Field(default_factory=dict)


def _select_min_similarity(
    request: RetrievalRequest, tuning: PipelineTuningSettings
) -> float:
    if request.include_general_docs and "warranty_policy" in request.document_types:
        return tuning.min_sim_warranty_general
    if request.product_model or request.document_ids:
        return tuning.min_sim_model_scoped
    if request.brand:
        return tuning.min_sim_brand_scoped
    return tuning.min_sim_unscoped


async def _run_one(
    request: RetrievalRequest,
    *,
    semaphore: asyncio.Semaphore,
    embedding_service: BaseEmbeddingService,
    tuning: PipelineTuningSettings,
    session_factory: Callable[[], Any],
) -> tuple[str, list[dict[str, Any]], str | None]:
    async with semaphore:

        async def query():
            async with session_factory() as session:
                return await execute_hybrid_rrf_search(
                    query_text=request.query,
                    product_model=request.product_model,
                    brand=request.brand,
                    include_general_docs=request.include_general_docs,
                    exact_keyword=request.error_code,
                    top_k=min(20, request.top_k * 2),
                    vector_weight=tuning.rrf_vector_weight,
                    fts_weight=tuning.rrf_fts_weight,
                    db=session,
                    embedding_service=embedding_service,
                    document_ids=request.document_ids or None,
                    doc_types=request.document_types or None,
                    rrf_k=tuning.rrf_k,
                    exact_keyword_boost=tuning.rrf_exact_keyword_boost,
                    min_similarity=_select_min_similarity(request, tuning),
                    min_rrf_score=compute_effective_min_rrf(tuning),
                    iterative_scan_mode=tuning.pgvector_iterative_scan,
                    max_scan_tuples=tuning.pgvector_max_scan_tuples,
                )

        for attempt in range(tuning.retrieval_retry_attempts):
            try:
                rows = await asyncio.wait_for(
                    query(), timeout=tuning.retrieval_timeout_seconds
                )
                return (
                    request.sub_query_id,
                    rerank_candidates(rows, request, tuning),
                    None,
                )
            except asyncio.TimeoutError:
                if attempt + 1 == tuning.retrieval_retry_attempts:
                    return request.sub_query_id, [], "timeout"
                logger.warning(
                    "Retrieval branch timed out; retrying",
                    extra={
                        "sub_query_id": request.sub_query_id,
                        "attempt": attempt + 1,
                    },
                )
            except Exception as exc:  # isolate one branch from siblings
                logger.warning(
                    "Retrieval branch failed",
                    extra={"sub_query_id": request.sub_query_id, "error": str(exc)},
                )
                return request.sub_query_id, [], f"{type(exc).__name__}: {exc}"
    return request.sub_query_id, [], "timeout"


async def execute_retrieval_requests(
    requests: list[RetrievalRequest],
    *,
    embedding_service: BaseEmbeddingService,
    tuning: PipelineTuningSettings,
    session_factory: Callable[[], Any] = AsyncSessionLocal,
) -> RetrievalBatchOutcome:
    if not requests:
        return RetrievalBatchOutcome()
    seen: set[str] = set()
    for request in requests:
        if request.sub_query_id in seen:
            raise ValueError(
                f"Duplicate sub_query_id in retrieval batch: {request.sub_query_id}"
            )
        seen.add(request.sub_query_id)
    semaphore = asyncio.Semaphore(tuning.max_concurrent_retrievals)

    outcomes = await asyncio.gather(
        *(
            _run_one(
                request,
                semaphore=semaphore,
                embedding_service=embedding_service,
                tuning=tuning,
                session_factory=session_factory,
            )
            for request in requests
        )
    )
    results = {sub_id: rows for sub_id, rows, _ in outcomes}
    errors = {sub_id: error for sub_id, _, error in outcomes if error is not None}
    return RetrievalBatchOutcome(results=results, errors=errors)
