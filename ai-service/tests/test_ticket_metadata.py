import json
from pathlib import Path

import pytest

FIXTURES = (
    Path(__file__).resolve().parents[2] / "contracts/fixtures/ticket-metadata.v1.json"
)


def test_shared_metadata_fixtures_agree_with_ai_validator():
    from app.schemas.ticket_metadata import valid_ticket_metadata

    for case in json.loads(FIXTURES.read_text(encoding="utf-8")):
        assert (
            valid_ticket_metadata(case["definition"], case["value"]) == case["valid"]
        ), case["name"]


def test_proposal_helper_rejects_forged_ids_and_requires_nonblank_draft():
    from app.schemas.ticket_metadata import propose_support_ticket

    for payload in (
        {"subject": " ", "description": "No lights"},
        {"subject": "No power", "description": "No lights", "proposal_id": "forged"},
        {"subject": "No power", "description": "No lights", "mcp_tool_logs": []},
    ):
        with pytest.raises(ValueError):
            propose_support_ticket(payload)


def test_proposal_helper_returns_valid_draft_without_public_id():
    from app.schemas.ticket_metadata import propose_support_ticket

    payload = {"subject": "No power", "description": "No lights"}
    assert propose_support_ticket(payload) == {
        "action": "create_ticket",
        "payload": payload,
    }
