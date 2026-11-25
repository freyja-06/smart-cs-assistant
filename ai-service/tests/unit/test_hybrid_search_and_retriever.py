import pytest
from app.config import PipelineTuningSettings
from app.core.hybrid_search import (
    _parse_valid_uuids,
    _passes_similarity_gate,
    build_lexical_tsquery,
)
from app.services.orchestration.state import RetrievalRequest
from app.services.retrieval.reranker import rerank_candidates
from app.services.retrieval.retriever import (
    RetrievalBatchOutcome,
    _select_min_similarity,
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


def test_rrf_fallback_accepts_low_vector_high_rrf():
    assert _passes_similarity_gate(
        vector_score=0.31,
        threshold=0.45,
        exact_keyword=None,
        rrf_score=0.0164,
        min_rrf_score=0.015,
    )
    assert not _passes_similarity_gate(
        vector_score=0.31,
        threshold=0.45,
        exact_keyword=None,
        rrf_score=0.0149,
        min_rrf_score=0.015,
    )
    assert _passes_similarity_gate(
        vector_score=0.31,
        threshold=0.45,
        exact_keyword="H99",
        rrf_score=0.0,
        min_rrf_score=0.015,
    )


def test_warranty_general_docs_use_relaxed_similarity_floor():
    request = RetrievalRequest(
        query="bao hanh can hoa don khong?",
        brand="LG",
        product_model="F2515SNTG",
        document_types=["warranty_policy"],
        include_general_docs=True,
    )
    tuning = PipelineTuningSettings()
    assert _select_min_similarity(request, tuning) == tuning.min_sim_warranty_general


def test_reranker_matches_error_code_with_optional_separator():
    request = RetrievalRequest(query="lỗi", error_code="H41", top_k=2)
    rows = [
        {"chunk_id": "spaced", "content": "Mã lỗi H 41", "rrf_score": 0.01},
        {"chunk_id": "other", "content": "Mã lỗi H 42", "rrf_score": 0.01},
    ]
    result = rerank_candidates(rows, request, PipelineTuningSettings())
    assert result[0]["chunk_id"] == "spaced"


@pytest.mark.anyio
async def test_empty_retrieval_batch():
    outcome = await execute_retrieval_requests(
        [], embedding_service=None, tuning=PipelineTuningSettings()
    )
    assert outcome == RetrievalBatchOutcome()
