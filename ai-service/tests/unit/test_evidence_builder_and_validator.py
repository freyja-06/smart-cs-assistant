import pytest
from app.config import PipelineTuningSettings
from app.services.evidence.evidence_builder import build_evidence_items
from app.services.evidence.evidence_validator import (
    _contains_exact_error_code,
    _scope_similarity_floor,
    compute_effective_min_rrf,
    validate_evidence_bundle,
)
from app.services.orchestration.state import (
    EvidenceStatus,
    IntentType,
    QueryState,
    QueryStrategy,
    QuerySubTask,
)


def _task(sub_query_id="Q1", intent=IntentType.MANUAL_USAGE, **kwargs):
    return QuerySubTask(
        sub_query_id=sub_query_id, query="query", intent=intent, **kwargs
    )


def _state(tasks):
    return QueryState(
        trace_id="t1",
        raw_query="query",
        normalized_query="query",
        intent=tasks[0].intent,
        strategy=QueryStrategy.MULTI_SOURCE,
        sub_tasks=tasks,
    )


def _row(chunk_id, *, rrf=1.0, document_id="doc-a", chunk_index=0, **extra):
    row = {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "chunk_index": chunk_index,
        "content": extra.pop("content", f"content {chunk_id}"),
        "file_name": extra.pop("file_name", "manual.pdf"),
        "page_number": extra.pop("page_number", 3),
        "rrf_score": rrf,
    }
    row.update(extra)
    return row


def test_warranty_general_doc_floor_is_relaxed():
    task = _task(
        intent=IntentType.WARRANTY,
        include_general_docs=True,
        product_model="F2515SNTG",
        document_types=["warranty_policy"],
    )
    tuning = PipelineTuningSettings()
    assert _scope_similarity_floor(task, tuning) == tuning.min_sim_warranty_general


def test_exact_error_code_accepts_optional_separator():
    assert _contains_exact_error_code("Mã lỗi H 99 trên remote", "H99")
    assert _contains_exact_error_code("Mã lỗi H-41 trên remote", "H41")
    assert not _contains_exact_error_code("Mã lỗi H999", "H99")


def test_dedupe_chunk_id_keeps_highest_rrf():
    task = _task()
    items, _ = build_evidence_items(
        [task],
        {"Q1": [_row("c1", rrf=0.2), _row("c1", rrf=0.9)]},
        PipelineTuningSettings(),
    )
    assert len(items) == 1
    assert items[0].rrf_score == 0.9


def test_top_k_selected_by_rrf_then_ordered_by_chunk_index():
    task = _task()
    rows = [
        _row("c12", rrf=0.9, chunk_index=12),
        _row("c3", rrf=0.7, chunk_index=3),
        _row("c7", rrf=0.8, chunk_index=7),
        _row("c3", rrf=0.2, chunk_index=3),
    ]
    items, _ = build_evidence_items([task], {"Q1": rows}, PipelineTuningSettings())
    assert [item.chunk_index for item in items] == [3, 7, 12]
    assert items[0].fusion_rank == 3


def test_partial_status_does_not_mix_chunks_across_sub_queries():
    tasks = [_task("Q1"), _task("Q2")]
    items, _ = build_evidence_items(
        tasks,
        {"Q1": [_row("c1", document_id="doc-a")], "Q2": [_row("c2", rrf=0.001)]},
        PipelineTuningSettings(),
    )
    bundle, sufficiency = validate_evidence_bundle(
        _state(tasks), items, None, PipelineTuningSettings()
    )
    assert bundle.overall_status == EvidenceStatus.PARTIAL
    assert sufficiency == pytest.approx(0.5)
    assert {item.sub_query_id for item in bundle.items} == {"Q1"}
    assert bundle.sub_query_results[1].status == EvidenceStatus.NOT_FOUND


def test_missing_error_code_reason_is_explicit():
    task = _task(intent=IntentType.ERROR_CODE_LOOKUP, error_code="E999")
    items, _ = build_evidence_items([task], {"Q1": []}, PipelineTuningSettings())
    bundle, _ = validate_evidence_bundle(
        _state([task]), items, None, PipelineTuningSettings()
    )
    assert (
        bundle.sub_query_results[0].missing_reason
        == "error_code_not_found_in_indexed_docs:E999"
    )


def test_conflicting_duration_across_two_documents_is_flagged():
    task = _task(intent=IntentType.WARRANTY)
    rows = [
        _row("c1", document_id="doc-a", content="Bảo hành 12 tháng"),
        _row("c2", document_id="doc-b", content="Bảo hành 24 tháng"),
    ]
    items, _ = build_evidence_items([task], {"Q1": rows}, PipelineTuningSettings())
    bundle, _ = validate_evidence_bundle(
        _state([task]), items, None, PipelineTuningSettings()
    )
    assert bundle.overall_status == EvidenceStatus.CONFLICTED
    assert "12" in bundle.sub_query_results[0].conflict_note


@pytest.mark.parametrize(
    ("rrf_k", "expected"),
    [(30, 0.02952), (45, 0.01989), (60, 0.015)],
)
def test_k_normalized_rrf_threshold(rrf_k, expected):
    tuning = PipelineTuningSettings(rrf_k=rrf_k, rrf_scale_reference_k=60)
    assert compute_effective_min_rrf(tuning) == pytest.approx(expected, abs=1e-5)


def test_exact_fts_signal_accepts_low_rrf_chunk():
    task = _task()
    rows = [
        _row(
            "c1",
            rrf=0.20,
            lexical_score=1.0,
            exact_match_hit=True,
        )
    ]
    items, _ = build_evidence_items([task], {"Q1": rows}, PipelineTuningSettings())
    bundle, _ = validate_evidence_bundle(
        _state([task]), items, None, PipelineTuningSettings()
    )
    assert bundle.overall_status == EvidenceStatus.SUFFICIENT


def test_processing_source_and_out_of_scope_documents_are_rejected():
    task = _task(selected_document_ids=["allowed-doc"])
    rows = [
        _row("c1", document_id="allowed-doc", source_status="processing"),
        _row("c2", document_id="other-doc"),
    ]
    items, _ = build_evidence_items([task], {"Q1": rows}, PipelineTuningSettings())
    bundle, _ = validate_evidence_bundle(
        _state([task]), items, None, PipelineTuningSettings()
    )
    assert bundle.overall_status == EvidenceStatus.NOT_FOUND
    assert bundle.items == []
