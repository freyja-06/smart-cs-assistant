"""Deterministic knowledge-source discovery replaces the removed MCP search tool."""

from app.config import PipelineTuningSettings
from app.services.catalog.source_selector import select_catalog_sources
from app.services.document_catalog import CatalogMemoryIndex
from app.services.evidence.citation_builder import build_mcp_tool_logs
from app.services.orchestration.state import (
    EvidenceBundle,
    EvidenceStatus,
    IntentType,
    QueryState,
    QueryStrategy,
    QuerySubTask,
    SubQueryEvidenceResult,
)


class _Cache:
    def __init__(self, index):
        self._index = index

    def get_memory_index(self):
        return self._index


def _index():
    return CatalogMemoryIndex(version="txid:1")


def test_source_selection_returns_document_ids_not_content_or_citations():
    task = QuerySubTask(
        sub_query_id="Q1",
        query="máy giặt LG báo lỗi",
        intent=IntentType.TROUBLESHOOTING,
        document_types=["manual"],
        brand="LG",
    )
    outcome = select_catalog_sources(
        task,
        _Cache(_index()),
        tenant_scope="default",
        tuning=PipelineTuningSettings(),
    )

    assert outcome.selected_document_ids == []
    assert not hasattr(outcome, "content")
    assert not hasattr(outcome, "citations")
    assert outcome.catalog_state == "empty"


def test_build_mcp_tool_logs_records_intent_tool_and_error_state():
    state = QueryState(
        trace_id="logs-1",
        raw_query="máy giặt LG báo lỗi IE",
        strategy=QueryStrategy.SINGLE_SOURCE,
        requires_retrieval=True,
        sub_tasks=[
            QuerySubTask(
                sub_query_id="Q1",
                query="máy giặt LG báo lỗi IE",
                intent=IntentType.ERROR_CODE_LOOKUP,
                error_code="IE",
            )
        ],
        evidence_bundle=EvidenceBundle(
            overall_status=EvidenceStatus.NOT_FOUND,
            sub_query_results=[
                SubQueryEvidenceResult(
                    sub_query_id="Q1",
                    query="máy giặt LG báo lỗi IE",
                    status=EvidenceStatus.NOT_FOUND,
                    missing_reason="no_sufficient_evidence",
                )
            ],
        ),
    )

    logs = build_mcp_tool_logs(state, error_subquery_ids={"Q1"})

    assert logs == [{"tool": "lookup_error_code", "status": "error"}]
