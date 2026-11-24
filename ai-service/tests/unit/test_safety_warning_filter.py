import pytest
from app.services.evidence.evidence_builder import extract_safety_warning
from app.services.orchestration.state import EvidenceItem, IntentType, QuerySubTask


def _item(doc_type: str, content: str) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=doc_type,
        sub_query_id="Q1",
        document_id="d1",
        chunk_id=doc_type,
        chunk_index=0,
        content=content,
        file_name="source.pdf",
        document_type=doc_type,
    )


def _task() -> QuerySubTask:
    return QuerySubTask(
        sub_query_id="Q1", query="E1", intent=IntentType.ERROR_CODE_LOOKUP
    )


@pytest.mark.parametrize("doc_type", ["warranty_policy"])
def test_nontechnical_documents_do_not_generate_warnings(doc_type):
    item = _item(doc_type, "Cảnh báo: không áp dụng bảo hành.")
    assert extract_safety_warning([_task()], [item]) is None


@pytest.mark.parametrize("doc_type", ["manual", "guide", "faq", "safety"])
def test_technical_and_safety_documents_generate_warnings(doc_type):
    item = _item(doc_type, "Warning: disconnect power.")
    assert extract_safety_warning([_task()], [item]) == "Warning: disconnect power."


def test_warranty_warning_is_excluded_from_mixed_evidence():
    items = [
        _item("warranty_policy", "Cảnh báo: không áp dụng bảo hành."),
        _item("safety", "Warning: disconnect power."),
    ]
    assert extract_safety_warning([_task()], items) == "Warning: disconnect power."
