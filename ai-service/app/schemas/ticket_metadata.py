import json
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SCHEMA_PATH = (
    Path(__file__).resolve().parents[3] / "contracts/ticket-metadata.v1.schema.json"
)
EVENT_DEFINITIONS = {
    "citation": "citationEvent",
    "safety_warning": "safetyWarningEvent",
    "suggested_action": "upstreamDraft",
    "mcp_tool_logs": "mcpToolLogsEvent",
}


@lru_cache
def _schema() -> dict[str, Any]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema


def ticket_draft_parameters() -> dict[str, Any]:
    return deepcopy(_schema()["$defs"]["ticketDraft"])


@lru_cache
def _validator(definition: str) -> Draft202012Validator:
    schema = _schema()
    return Draft202012Validator(
        {"$defs": schema["$defs"], "$ref": f"#/$defs/{definition}"},
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def valid_ticket_metadata(definition: str, value: Any) -> bool:
    return _validator(definition).is_valid(value)


def propose_support_ticket(payload: dict[str, Any]) -> dict[str, Any]:
    draft = {"action": "create_ticket", "payload": payload}
    if not valid_ticket_metadata("upstreamDraft", draft):
        raise ValueError("Invalid support ticket draft")
    return draft
