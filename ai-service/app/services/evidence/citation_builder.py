"""Layer 7C: schema-validated citations, tool logs, and ticket drafts."""

from typing import Any

from app.schemas.ticket_metadata import propose_support_ticket, valid_ticket_metadata
from app.services.orchestration.state import (
    EvidenceItem,
    EvidenceStatus,
    IntentType,
    QueryState,
    QueryStrategy,
)

_INTENT_TO_TOOL_ENUM = {
    IntentType.ERROR_CODE_LOOKUP: "lookup_error_code",
    IntentType.WARRANTY: "check_warranty_policy",
    IntentType.TROUBLESHOOTING: "search_user_manuals",
    IntentType.MANUAL_USAGE: "search_user_manuals",
    IntentType.SPECIFICATION: "search_user_manuals",
    IntentType.COMPARISON: "search_user_manuals",
}


def indexed_source(row: dict[str, Any]) -> dict[str, Any] | None:
    metadata = row.get("metadata") or {}
    content = row.get("content")
    if not isinstance(content, str) or not content.strip():
        return None
    source = {
        "file_name": metadata.get("file_name") or row.get("file_name"),
        "page_number": metadata.get("page_number") or row.get("page_number"),
        "doc_type": metadata.get("doc_type") or row.get("doc_type"),
        "section_title": (metadata.get("section_title") or "")[:500] or None,
        "snippet": content.strip()[:500],
    }
    return source if valid_ticket_metadata("citation", source) else None


def evidence_to_citation(item: EvidenceItem) -> dict[str, Any] | None:
    if (
        not item.content.strip()
        or not item.file_name.strip()
        or item.page_number is None
        or item.page_number < 1
    ):
        return None
    citation = {
        "file_name": item.file_name[:512],
        "page_number": int(item.page_number),
        "doc_type": item.document_type or "other",
        "section_title": item.section_title[:500] if item.section_title else None,
        "snippet": item.content.strip()[:500],
    }
    return citation if valid_ticket_metadata("citation", citation) else None


def build_validated_citations(
    items: list[EvidenceItem], *, max_citations: int = 50
) -> list[dict[str, Any]]:
    citations, seen = [], set()
    for item in items:
        if len(citations) >= min(max_citations, 50):
            break
        citation = evidence_to_citation(item)
        if citation is None:
            continue
        key = (
            citation["file_name"],
            citation["page_number"],
            citation["section_title"],
        )
        if key not in seen:
            seen.add(key)
            citations.append(citation)
    if citations and not valid_ticket_metadata(
        "citationEvent", {"citations": citations}
    ):
        return []
    return citations


def build_mcp_tool_logs(
    state: QueryState, *, error_subquery_ids: set[str] | None = None
) -> list[dict[str, str]]:
    errors = error_subquery_ids or set()
    tasks = {t.sub_query_id: t for t in state.sub_tasks}
    logs = []
    for result in state.evidence_bundle.sub_query_results:
        intent = tasks.get(result.sub_query_id, None)
        tool = _INTENT_TO_TOOL_ENUM.get(
            intent.intent if intent else state.intent, "search_user_manuals"
        )
        status = (
            "error"
            if result.sub_query_id in errors
            else ("no_result" if result.status == EvidenceStatus.NOT_FOUND else "ok")
        )
        logs.append({"tool": tool, "status": status})
    if state.suggested_action is not None:
        logs.append({"tool": "propose_support_ticket", "status": "ok"})
    logs = logs[:20]
    if logs and not valid_ticket_metadata("mcpToolLogsEvent", {"logs": logs}):
        return []
    return logs


def build_ticket_suggestion(state: QueryState) -> dict[str, Any] | None:
    if state.strategy not in {
        QueryStrategy.ACTION_WORKFLOW,
        QueryStrategy.FALLBACK,
    } and not (
        state.requires_retrieval
        and state.evidence_bundle.overall_status == EvidenceStatus.NOT_FOUND
    ):
        return None
    model = next(
        (
            e.canonical_value
            for e in state.resolved_entities
            if e.entity_type == "product_model" and e.is_confirmed and e.canonical_value
        ),
        None,
    )
    error = next(
        (
            e.canonical_value
            for e in state.resolved_entities
            if e.entity_type == "error_code" and e.is_confirmed and e.canonical_value
        ),
        None,
    )
    subject = " - ".join(
        filter(
            None, ["Yêu cầu hỗ trợ kỹ thuật", model, f"lỗi {error}" if error else None]
        )
    )[:255]
    payload = {
        "subject": subject,
        "description": (state.normalized_query or state.raw_query or subject)[:5000],
    }
    if model:
        payload["product_model"] = model[:100]
    if error:
        payload["error_code"] = error[:50]
    try:
        return propose_support_ticket(payload)
    except ValueError:
        return None
