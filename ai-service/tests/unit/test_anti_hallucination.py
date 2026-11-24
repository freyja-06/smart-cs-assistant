import pytest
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


def _run(code, content):
    task = QuerySubTask(
        sub_query_id="Q1",
        query=code,
        intent=IntentType.ERROR_CODE_LOOKUP,
        error_code=code,
    )
    row = {
        "chunk_id": "c1",
        "document_id": "doc-a",
        "chunk_index": 1,
        "content": content,
        "file_name": "manual.pdf",
        "page_number": 2,
        "vector_score": 0.92,
        "rrf_score": 0.03,
    }
    state = QueryState(
        trace_id="t1",
        raw_query=code,
        normalized_query=code,
        intent=IntentType.ERROR_CODE_LOOKUP,
        strategy=QueryStrategy.SINGLE_SOURCE,
        sub_tasks=[task],
    )
    items, _ = build_evidence_items([task], {"Q1": [row]}, PipelineTuningSettings())
    return validate_evidence_bundle(
        state, items, "cảnh báo an toàn", PipelineTuningSettings()
    )


@pytest.mark.parametrize(
    ("code", "content"),
    [
        ("E999", "Mã lỗi E123 và F04 cần kiểm tra"),
        ("F04", "Mã lỗi E12 cần kiểm tra"),
        ("IE", "Nồi chiên chỉ có mã E1 trong tài liệu"),
        ("E9", "Mã lỗi E999 không khớp ranh giới từ"),
    ],
)
def test_fabricated_or_boundary_mismatched_error_codes_are_not_found(code, content):
    bundle, _ = _run(code, content)
    assert bundle.overall_status == EvidenceStatus.NOT_FOUND
    assert bundle.citations == []
    assert bundle.safety_warning is None


def test_exact_error_code_in_content_is_accepted():
    bundle, _ = _run("E1", "Mã lỗi E1 và cảnh báo an toàn")
    assert bundle.overall_status == EvidenceStatus.SUFFICIENT
