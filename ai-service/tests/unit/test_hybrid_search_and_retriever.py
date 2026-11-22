import pytest
from app.config import PipelineTuningSettings
from app.core.hybrid_search import _parse_valid_uuids, build_lexical_tsquery
from app.services.orchestration.state import RetrievalRequest
from app.services.retrieval.reranker import rerank_candidates
from app.services.retrieval.retriever import (
    RetrievalBatchOutcome,
    execute_retrieval_requests,
)


def test_lexical_query_is_sanitized():
    query = build_lexical_tsquery(
        "Điều hòa Panasonic CS-XU9BKH-8 báo lỗi H11 là bị gì?", "H11"
    )
    assert query and "(h11)" in query and "là" not in query
    assert build_lexical_tsquery("là và bị có", None) is None


def test_invalid_uuid_rejected():
    with pytest.raises(ValueError):
        _parse_valid_uuids(["not-a-uuid"])


def test_reranker_word_boundary_and_none_safe():
    request = RetrievalRequest(query="lỗi", error_code="E99", top_k=2)
    tuning = PipelineTuningSettings()
    rows = [
        {"chunk_id": "b", "content": "E999", "rrf_score": None},
        {"chunk_id": "a", "content": "E99", "rrf_score": 0.01},
    ]
    result = rerank_candidates(rows, request, tuning)
    assert result[0]["chunk_id"] == "a"


@pytest.mark.anyio
async def test_empty_retrieval_batch():
    outcome = await execute_retrieval_requests(
        [], embedding_service=None, tuning=PipelineTuningSettings()
    )
    assert outcome == RetrievalBatchOutcome()
