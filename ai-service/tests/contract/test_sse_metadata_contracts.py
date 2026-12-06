import json
from pathlib import Path

from app.services.evidence.citation_builder import (
    build_mcp_tool_logs,
    build_ticket_suggestion,
    build_validated_citations,
)
from app.services.evidence.evidence_builder import extract_safety_warning
from app.services.orchestration.state import (
    EntityResolutionItem,
    EvidenceBundle,
    EvidenceItem,
    EvidenceStatus,
    IntentType,
    QueryState,
    QueryStrategy,
    QuerySubTask,
    SubQueryEvidenceResult,
)
from jsonschema import Draft202012Validator

SCHEMA_PATH = (
    Path(__file__).resolve().parents[3] / "contracts/ticket-metadata.v1.schema.json"
)
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _errors(definition, value):
    validator = Draft202012Validator(
        {"$defs": SCHEMA["$defs"], "$ref": f"#/$defs/{definition}"}
    )
    return list(validator.iter_errors(value))


def _item(item_id, *, file_name="manual.pdf", page=2, section=None):
    return EvidenceItem(
        evidence_id=item_id,
        sub_query_id="Q1",
        document_id="doc-a",
        chunk_id=f"chunk-{item_id}",
        chunk_index=1,
        content="Nội dung hướng dẫn",
        file_name=file_name,
        page_number=page,
        document_type="manual",
        section_title=section,
        rrf_score=0.5,
    )


def test_citation_preserves_missing_page_and_zero_page_distinctly():
    citations = build_validated_citations(
        [_item("none", page=None), _item("zero", page=0)]
    )
    assert citations == []


def test_citations_are_schema_valid_deduped_and_leak_free():
    items = [
        _item("1"),
        _item("2"),
        _item("3", section="Khác"),
        *[_item(f"x{i}", page=i + 3) for i in range(60)],
    ]
    citations = build_validated_citations(items)
    assert len(citations) == 50
    assert _errors("citationEvent", {"citations": citations}) == []
    for citation in citations:
        assert set(citation) <= {
            "file_name",
            "page_number",
            "doc_type",
            "section_title",
            "snippet",
        }
    keys = [(c["file_name"], c["page_number"], c["section_title"]) for c in citations]
    assert len(keys) == len(set(keys))


def test_safety_warning_requires_real_content_and_valid_schema():
    task = QuerySubTask(
        sub_query_id="Q1", query="E1", intent=IntentType.ERROR_CODE_LOOKUP
    )
    assert extract_safety_warning([task], []) is None
    whitespace = _item("1")
    whitespace.content = "   \n\t  "
    assert extract_safety_warning([task], [whitespace]) is None
    genuine = _item("2")
    genuine.content = "E1: ngắt nguồn điện ngay khi phát hiện lỗi."
    warning = extract_safety_warning([task], [genuine])
    citations = build_validated_citations([genuine])
    assert citations
    assert warning
    assert _errors("citationEvent", {"citations": citations}) == []
    assert _errors("safetyWarningEvent", {"safety_warning": warning}) == []


def test_ticket_suggestion_passes_upstream_draft_without_proposal_id():
    state = QueryState(
        trace_id="t1",
        raw_query="Máy lỗi E1",
        normalized_query="Máy lỗi E1",
        intent=IntentType.ERROR_CODE_LOOKUP,
        strategy=QueryStrategy.ACTION_WORKFLOW,
        resolved_entities=[
            EntityResolutionItem(
                entity_type="product_model",
                original_value="HD9252/90",
                canonical_value="HD9252/90",
                match_type="exact",
                is_confirmed=True,
            ),
            EntityResolutionItem(
                entity_type="error_code",
                original_value="E999",
                canonical_value="E999",
                match_type="exact",
                is_confirmed=True,
            ),
        ],
        evidence_bundle=EvidenceBundle(overall_status=EvidenceStatus.NOT_FOUND),
    )
    draft = build_ticket_suggestion(state)
    assert draft is not None
    assert draft["action"] == "create_ticket"
    assert draft["payload"]["product_model"] == "HD9252/90"
    assert draft["payload"]["error_code"] == "E999"
    assert "proposal_id" not in draft
    assert _errors("upstreamDraft", draft) == []


def test_mcp_tool_logs_cover_enum_and_status_contract():
    tasks = [
        QuerySubTask(
            sub_query_id="Q1", query="E1", intent=IntentType.ERROR_CODE_LOOKUP
        ),
        QuerySubTask(sub_query_id="Q2", query="bảo hành", intent=IntentType.WARRANTY),
        QuerySubTask(
            sub_query_id="Q3", query="cách dùng", intent=IntentType.MANUAL_USAGE
        ),
    ]
    results = [
        SubQueryEvidenceResult(
            sub_query_id="Q1", query="E1", status=EvidenceStatus.SUFFICIENT
        ),
        SubQueryEvidenceResult(
            sub_query_id="Q2", query="bảo hành", status=EvidenceStatus.NOT_FOUND
        ),
        SubQueryEvidenceResult(
            sub_query_id="Q3", query="cách dùng", status=EvidenceStatus.SUFFICIENT
        ),
    ]
    state = QueryState(
        trace_id="t1",
        raw_query="q",
        intent=IntentType.MANUAL_USAGE,
        sub_tasks=tasks,
        suggested_action={"action": "create_ticket"},
        evidence_bundle=EvidenceBundle(sub_query_results=results),
    )
    logs = build_mcp_tool_logs(state, error_subquery_ids={"Q3"})
    assert _errors("mcpToolLogsEvent", {"logs": logs}) == []
    assert len(logs) <= 20
    assert {log["tool"] for log in logs} == {
        "lookup_error_code",
        "check_warranty_policy",
        "search_user_manuals",
        "propose_support_ticket",
    }
    assert {log["status"] for log in logs} == {"ok", "no_result", "error"}
