"""Internal ticket dispatch and schema-validated ticket suggestions."""

from uuid import uuid4

import pytest
from app.mcp import server
from app.mcp.server import call_ticket_execution_tool
from app.mcp.tools.execute_support_ticket import TicketExecutionInput
from app.schemas.ticket_metadata import valid_ticket_metadata
from app.services.evidence.citation_builder import build_ticket_suggestion
from app.services.orchestration.state import (
    EntityResolutionItem,
    QueryState,
    QueryStrategy,
)
from httpx import URL


@pytest.mark.anyio
async def test_internal_ticket_dispatcher_calls_registered_executor(monkeypatch):
    seen = {}

    async def fake_execute(command, callback_url, callback_secret):
        seen["command"] = command
        seen["url"] = callback_url
        seen["secret"] = callback_secret
        return {"ticket_id": "ticket-1", "status": "created"}

    monkeypatch.setitem(
        server.MCP_EXECUTION_REGISTRY, "create_support_ticket", fake_execute
    )
    confirmation_id = uuid4()

    result = await call_ticket_execution_tool(
        TicketExecutionInput(confirmation_id=confirmation_id),
        URL("http://backend.internal/api/v1/internal/tickets/execute"),
        "dispatch-secret",
    )

    assert result == {"ticket_id": "ticket-1", "status": "created"}
    assert seen["command"].confirmation_id == confirmation_id
    assert str(seen["url"]).endswith("/api/v1/internal/tickets/execute")
    assert seen["secret"] == "dispatch-secret"


def test_ticket_suggestion_is_schema_valid_and_never_auto_created():
    state = QueryState(
        trace_id="ticket-suggestion",
        raw_query="Máy giặt LG T2310VBTN báo lỗi IE",
        normalized_query="Máy giặt LG T2310VBTN báo lỗi IE",
        strategy=QueryStrategy.FALLBACK,
        resolved_entities=[
            EntityResolutionItem(
                entity_type="product_model",
                original_value="T2310VBTN",
                canonical_value="T2310VBTN",
                match_type="exact",
                confidence=1.0,
                is_confirmed=True,
            ),
            EntityResolutionItem(
                entity_type="error_code",
                original_value="IE",
                canonical_value="IE",
                match_type="exact",
                confidence=1.0,
                is_confirmed=True,
            ),
        ],
    )

    suggestion = build_ticket_suggestion(state)

    assert suggestion is not None
    assert suggestion["action"] == "create_ticket"
    assert suggestion["payload"]["product_model"] == "T2310VBTN"
    assert suggestion["payload"]["error_code"] == "IE"
    assert valid_ticket_metadata("upstreamDraft", suggestion)
