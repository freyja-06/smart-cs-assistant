from app.config import PipelineTuningSettings
from app.services.evidence.evidence_builder import build_evidence_items
from app.services.evidence.evidence_validator import validate_evidence_bundle
from app.services.orchestration.state import (
    EvidenceStatus,
    IntentType,
    QueryState,
    QueryStrategy,
    QuerySubTask,
)


def _state(task: QuerySubTask) -> QueryState:
    return QueryState(
        trace_id="t1",
        raw_query=task.query,
        normalized_query=task.query,
        intent=task.intent,
        strategy=QueryStrategy.SINGLE_SOURCE,
        sub_tasks=[task],
    )


def test_missing_source_metadata_is_not_fabricated_or_cited():
    task = QuerySubTask(
        sub_query_id="Q1", query="manual", intent=IntentType.MANUAL_USAGE
    )
    items, _ = build_evidence_items(
        [task],
        {
            "Q1": [
                {
                    "chunk_id": "c1",
                    "document_id": "d1",
                    "content": "x",
                    "rrf_score": 1.0,
                }
            ]
        },
        PipelineTuningSettings(),
    )
    assert items[0].file_name == ""
    assert items[0].page_number is None
    bundle, _ = validate_evidence_bundle(
        _state(task), items, None, PipelineTuningSettings()
    )
    assert bundle.overall_status == EvidenceStatus.NOT_FOUND
    assert bundle.items == []
    assert bundle.citations == []


def test_safety_warning_only_comes_from_validated_items():
    task = QuerySubTask(
        sub_query_id="Q1",
        query="E1",
        intent=IntentType.ERROR_CODE_LOOKUP,
        error_code="E1",
    )
    raw = [
        {
            "chunk_id": "c1",
            "document_id": "d1",
            "content": "E1 cảnh báo an toàn",
            "file_name": "manual.pdf",
            "page_number": 1,
            "rrf_score": 0.001,
        }
    ]
    items, _ = build_evidence_items([task], {"Q1": raw}, PipelineTuningSettings())
    bundle, _ = validate_evidence_bundle(
        _state(task), items, "cảnh báo an toàn", PipelineTuningSettings()
    )
    assert bundle.overall_status == EvidenceStatus.NOT_FOUND
    assert bundle.safety_warning is None


def test_validated_safety_warning_is_retained():
    task = QuerySubTask(
        sub_query_id="Q1",
        query="E1",
        intent=IntentType.ERROR_CODE_LOOKUP,
        error_code="E1",
    )
    raw = [
        {
            "chunk_id": "c1",
            "document_id": "d1",
            "content": "E1 cảnh báo an toàn",
            "file_name": "manual.pdf",
            "page_number": 1,
            "rrf_score": 1.0,
        }
    ]
    items, _ = build_evidence_items([task], {"Q1": raw}, PipelineTuningSettings())
    bundle, _ = validate_evidence_bundle(
        _state(task), items, "cảnh báo an toàn", PipelineTuningSettings()
    )
    assert bundle.overall_status == EvidenceStatus.SUFFICIENT
    assert bundle.safety_warning == "cảnh báo an toàn"
