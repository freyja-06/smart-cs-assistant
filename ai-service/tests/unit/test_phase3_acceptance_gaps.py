import pytest
from app.config import PipelineTuningSettings
from app.services.evidence.evidence_builder import (
    build_evidence_items,
    focus_exclusion_content,
)
from app.services.evidence.evidence_validator import validate_evidence_bundle
from app.services.orchestration.state import (
    EvidenceStatus,
    IntentType,
    QueryState,
    QuerySubTask,
)


def _validate(row, selected=None):
    task = QuerySubTask(
        sub_query_id="Q1",
        query="hướng dẫn",
        intent=IntentType.MANUAL_USAGE,
        selected_document_ids=selected or [],
    )
    state = QueryState(trace_id="tc", raw_query="hướng dẫn", sub_tasks=[task])
    items, warning = build_evidence_items(
        [task], {"Q1": [row]}, PipelineTuningSettings()
    )
    return validate_evidence_bundle(state, items, warning, PipelineTuningSettings())[0]


def _row(**updates):
    row = {
        "chunk_id": "c1",
        "document_id": "d1",
        "content": "Cảnh báo an toàn nguy hiểm",
        "file_name": "manual.pdf",
        "page_number": 1,
        "rrf_score": 0.04,
    }
    row.update(updates)
    return row


def test_tc07_rejects_all_three_weak_signals():
    bundle = _validate(
        _row(
            rrf_score=0.005, vector_score=0.35, exact_match_hit=False, lexical_score=0.0
        )
    )
    assert bundle.overall_status == EvidenceStatus.NOT_FOUND
    assert bundle.items == []
    assert bundle.citations == []


@pytest.mark.parametrize(
    "row,selected",
    [
        (_row(rrf_score=0.001), None),
        (_row(source_status="processing"), None),
        (_row(document_id="wrong"), ["allowed"]),
    ],
    ids=["low-rrf", "processing", "out-of-scope"],
)
def test_tc12_rejected_warning_does_not_leak(row, selected):
    bundle = _validate(row, selected)
    assert bundle.overall_status == EvidenceStatus.NOT_FOUND
    assert bundle.safety_warning is None


def test_tc15_focus_exclusions_filters_guidance():
    content = "Phần mở đầu không liên quan\nKhông được bảo hành khi rơi vỡ\nNên dùng giấy tờ gốc\nĐiều khoản kết thúc"
    focused = focus_exclusion_content(content, "Trường hợp nào không được bảo hành?")
    assert "không được bảo hành" in focused.casefold()
    assert "nên dùng" not in focused.casefold()
    assert "Phần mở đầu" not in focused
