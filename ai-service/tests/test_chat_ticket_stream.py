"""SSE ticket-metadata ordering and trusted-backend filtering."""

import re

import pytest
from app.config import Settings, get_settings
from app.core.dependencies import get_agent_service
from app.main import app
from app.services.base import AgentStreamMetadata


class _MetadataAgent:
    async def invoke(self, message: str, **kwargs):
        return {
            "answer": "ok",
            "model": "deterministic-test",
            "usage": None,
            "latency_ms": 1.0,
        }

    async def stream(self, message: str, **kwargs):
        yield "Xin chào"
        yield AgentStreamMetadata(
            events={
                "citation": {
                    "citations": [
                        {
                            "file_name": "manual.pdf",
                            "page_number": 1,
                            "doc_type": "manual",
                        }
                    ]
                },
                "safety_warning": {"safety_warning": "Ngắt điện trước khi vệ sinh."},
                "suggested_action": {
                    "action": "create_ticket",
                    "payload": {
                        "subject": "Cần hỗ trợ",
                        "description": "Thiết bị báo lỗi",
                    },
                },
                "mcp_tool_logs": {
                    "logs": [{"tool": "search_user_manuals", "status": "success"}]
                },
            }
        )


def _event_names(body: str) -> list[str]:
    return re.findall(r"event: ([^\r\n]+)", body)


@pytest.fixture(autouse=True)
def _overrides():
    app.dependency_overrides[get_agent_service] = lambda: _MetadataAgent()
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, ticket_dispatch_secret="test-secret"
    )
    yield
    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_trusted_stream_emits_all_validated_metadata_after_tokens(client):
    response = await client.post(
        "/api/v1/chat/stream",
        json={"message": "hello"},
        headers={"Authorization": "Bearer test-secret"},
    )

    assert response.status_code == 200
    assert _event_names(response.text) == [
        "token",
        "citation",
        "safety_warning",
        "suggested_action",
        "mcp_tool_logs",
        "timing",
        "done",
    ]


@pytest.mark.anyio
async def test_untrusted_stream_filters_internal_ticket_metadata(client):
    response = await client.post("/api/v1/chat/stream", json={"message": "hello"})

    assert response.status_code == 200
    assert _event_names(response.text) == [
        "token",
        "citation",
        "safety_warning",
        "timing",
        "done",
    ]
    assert "mcp_tool_logs" not in response.text
