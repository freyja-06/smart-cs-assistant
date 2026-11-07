"""Tests for Structured Tracing & Span Instrumentation."""

import asyncio

import pytest
from app.core.telemetry import (
    get_current_spans,
    get_spans_summary,
    reset_current_spans,
    trace_span,
)


@pytest.mark.asyncio
async def test_trace_span_basic():
    """Test standard span recording with start, end, duration_ms, status, attributes."""
    reset_current_spans()
    assert get_current_spans() == []
    assert get_spans_summary() == {}

    async with trace_span("test_span", {"key": "val"}) as span:
        assert span["name"] == "test_span"
        assert span["attributes"] == {"key": "val"}
        await asyncio.sleep(0.01)

    spans = get_current_spans()
    assert len(spans) == 1
    recorded = spans[0]
    assert recorded["name"] == "test_span"
    assert recorded["status"] == "OK"
    assert recorded["duration_ms"] > 0.0
    assert recorded["attributes"] == {"key": "val"}
    assert "start_time" in recorded
    assert "end_time" in recorded
    assert recorded["end_time"] >= recorded["start_time"]

    summary = get_spans_summary()
    assert "test_span" in summary
    assert summary["test_span"] == recorded["duration_ms"]


@pytest.mark.asyncio
async def test_trace_span_error_handling():
    """Test error handling in trace_span records status ERROR and re-raises exception."""
    reset_current_spans()

    with pytest.raises(ValueError, match="Something went wrong"):
        async with trace_span("failing_operation", {"attempt": 1}):
            await asyncio.sleep(0.005)
            raise ValueError("Something went wrong")

    spans = get_current_spans()
    assert len(spans) == 1
    failed_span = spans[0]
    assert failed_span["name"] == "failing_operation"
    assert failed_span["status"] == "ERROR"
    assert failed_span["error"] == "Something went wrong"
    assert failed_span["duration_ms"] > 0.0
    assert failed_span["attributes"] == {"attempt": 1}

    summary = get_spans_summary()
    assert "failing_operation" in summary


@pytest.mark.asyncio
async def test_trace_span_async_context_isolation():
    """Test async context isolation: concurrent tasks do not cross-contaminate spans."""

    async def worker(task_id: int):
        reset_current_spans()
        async with trace_span(f"task_{task_id}_span_1"):
            await asyncio.sleep(0.01 * task_id)
        async with trace_span(f"task_{task_id}_span_2"):
            await asyncio.sleep(0.005)

        spans = get_current_spans()
        summary = get_spans_summary()
        return spans, summary

    # Run 3 concurrent workers
    results = await asyncio.gather(
        worker(1),
        worker(2),
        worker(3),
    )

    for idx, (spans, summary) in enumerate(results, start=1):
        span_names = [s["name"] for s in spans]
        assert span_names == [f"task_{idx}_span_1", f"task_{idx}_span_2"]
        assert f"task_{idx}_span_1" in summary
        assert f"task_{idx}_span_2" in summary
        # Ensure no cross contamination from other tasks
        for other in [1, 2, 3]:
            if other != idx:
                assert f"task_{other}_span_1" not in summary
                assert f"task_{other}_span_2" not in summary


@pytest.mark.asyncio
async def test_reset_current_spans():
    """Test that reset_current_spans empties the recorded spans."""
    reset_current_spans()
    async with trace_span("op_1"):
        pass

    assert len(get_current_spans()) == 1
    reset_current_spans()
    assert len(get_current_spans()) == 0
    assert get_spans_summary() == {}


@pytest.mark.asyncio
async def test_hybrid_search_spans():
    """Test that execute_hybrid_rrf_search records query_embedding and postgres_rrf_query spans."""
    from unittest.mock import AsyncMock, MagicMock

    from app.core.hybrid_search import execute_hybrid_rrf_search

    reset_current_spans()
    mock_db = MagicMock()
    mock_mappings = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "document_id": "22222222-2222-2222-2222-222222222222",
            "chunk_index": 0,
            "content": "Sample content",
            "metadata": {"file_name": "sample.pdf", "page_number": 1},
            "vector_sim": 0.95,
            "fts_score": 1.5,
            "rrf_score": 0.03,
        }
    ]
    mock_exec_res = MagicMock()
    mock_mappings_res = MagicMock()
    mock_mappings_res.all.return_value = mock_mappings
    mock_exec_res.mappings.return_value = mock_mappings_res
    mock_db.execute = AsyncMock(return_value=mock_exec_res)

    mock_emb = AsyncMock()
    mock_emb.embed.return_value = {"embedding": [[0.1] * 768]}

    results = await execute_hybrid_rrf_search(
        query_text="mã lỗi E10",
        db=mock_db,
        embedding_service=mock_emb,
    )
    assert len(results) == 1

    summary = get_spans_summary()
    assert "query_embedding" in summary
    assert "postgres_rrf_query" in summary
    spans = get_current_spans()
    span_names = [s["name"] for s in spans]
    assert "query_embedding" in span_names
    assert "postgres_rrf_query" in span_names
