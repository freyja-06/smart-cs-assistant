import asyncio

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


class _FakeSession:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, *exc):
        return False


def _retry_tuning():
    return PipelineTuningSettings(
        retrieval_timeout_seconds=0.11,
        retrieval_retry_attempts=2,
    )


@pytest.mark.anyio
async def test_timed_out_retrieval_branch_is_retried(monkeypatch):
    calls = 0

    async def fake_search(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            await asyncio.sleep(0.5)
        return [{"chunk_id": "ok", "content": "nội dung hợp lệ", "rrf_score": 0.02}]

    monkeypatch.setattr(
        "app.services.retrieval.retriever.execute_hybrid_rrf_search", fake_search
    )
    request = RetrievalRequest(sub_query_id="Q1", query="nội dung", top_k=2)

    outcome = await execute_retrieval_requests(
        [request],
        embedding_service=None,
        tuning=_retry_tuning(),
        session_factory=_FakeSession,
    )

    assert outcome.errors == {}
    assert outcome.results["Q1"][0]["chunk_id"] == "ok"


@pytest.mark.anyio
async def test_persistent_retrieval_timeout_still_reports_error(monkeypatch):
    async def fake_search(**kwargs):
        await asyncio.sleep(0.5)
        return []

    monkeypatch.setattr(
        "app.services.retrieval.retriever.execute_hybrid_rrf_search", fake_search
    )
    request = RetrievalRequest(sub_query_id="Q1", query="nội dung", top_k=2)

    outcome = await execute_retrieval_requests(
        [request],
        embedding_service=None,
        tuning=_retry_tuning(),
        session_factory=_FakeSession,
    )

    assert outcome.errors == {"Q1": "timeout"}
    assert outcome.results["Q1"] == []
