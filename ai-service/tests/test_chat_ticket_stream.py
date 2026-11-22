import pytest

pytest.skip(
    "Replaced by deterministic pipeline tests in Phases 1-4",
    allow_module_level=True,
)
import asyncio  # noqa: E402
import json  # noqa: E402
from importlib import import_module  # noqa: E402
from unittest.mock import AsyncMock  # noqa: E402

import pytest  # noqa: E402
from app.config import Settings, get_settings  # noqa: E402
from app.core.dependencies import get_agent_service  # noqa: E402
from app.main import app  # noqa: E402
from app.services.agents import h_agent  # noqa: E402
from app.services.agents.graph import workflow  # noqa: E402
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage  # noqa: E402

LOOKUP = "lookup_error_code"
MANUAL = "search_user_manuals"
WARRANTY = "check_warranty_policy"
PROPOSE = "propose_support_ticket"
DRAFT = {"subject": "Washer OE", "description": "No drainage", "error_code": "OE"}
DISPATCH_SECRET = "fixture-dispatch"
SOURCE = {"file_name": "Official.pdf", "page_number": 3, "doc_type": "faq"}


def tool_call(name, args, index):
    return {
        "name": name,
        "args": json.dumps(args),
        "id": f"call-{index}",
        "index": index,
    }


def fake_llm(monkeypatch, rounds):
    class Model:
        model = "test-model"

        def bind_tools(self, tools):
            assert {tool["function"]["name"] for tool in tools} == {
                LOOKUP,
                MANUAL,
                WARRANTY,
                PROPOSE,
                "search_knowledge_sources",
            }
            return self

        async def astream(self, messages):
            for chunk in rounds(messages):
                yield chunk

    monkeypatch.setattr(workflow, "_create_llm", lambda *_, **__: Model())


@pytest.mark.anyio
async def test_nonstream_graph_uses_provider_invoke(monkeypatch):
    calls = []

    class Model:
        model = "test-model"

        def bind_tools(self, tools):
            return self

        async def astream(self, messages):
            raise AssertionError("non-stream request used provider streaming")
            yield

        async def ainvoke(self, messages):
            calls.append("ainvoke")
            return AIMessage(content="Final response")

    monkeypatch.setattr(workflow, "_create_llm", lambda *_, **__: Model())
    result = await h_agent.HAgentService(Settings()).invoke("Help")
    assert "không tìm thấy" in result["answer"]
    assert calls == ["ainvoke"]


def sse_events(response):
    return [
        (lines[0][7:], json.loads(lines[1][6:]))
        for event in response.text.replace("\r\n", "\n").split("\n\n")
        if (lines := event.splitlines()) and lines[0].startswith("event: ")
    ]


def test_combine_stream_chunks_does_not_return_empty_initial_chunk():
    result = workflow._combine_chunks(
        [AIMessageChunk(content=""), AIMessageChunk(content="Hello")]
    )

    assert workflow._message_text(result) == "Hello"


def test_system_instruction_routes_symptoms_to_manual_search():
    instruction = workflow._build_system_instruction()
    tools = {tool["function"]["name"]: tool for tool in workflow._build_llm_tools()}

    assert "không truyền toàn bộ mô tả triệu chứng thành error_code" in instruction
    assert "Nếu có mã lỗi cụ thể, ưu tiên gọi lookup_error_code" in instruction
    assert "Nếu không có mã lỗi cụ thể, gọi search_user_manuals" in instruction
    assert "Không hỏi mã lỗi hoặc mã model trước khi tìm tài liệu" in instruction
    assert "chỉ dùng product_model khi khách cung cấp đúng mã model" in instruction
    assert "Mọi câu hỏi có từ bảo hành hoặc chính sách bảo hành" in instruction
    assert "không biến điều kiện phục vụ, phí" in instruction
    lookup = tools[LOOKUP]["function"]
    lookup_code = lookup["parameters"]["properties"]["error_code"]
    manual_model = tools[MANUAL]["function"]["parameters"]["properties"][
        "product_model"
    ]
    assert "mã lỗi cụ thể" in lookup["description"]
    assert "không truyền toàn bộ mô tả triệu chứng" in lookup_code["description"]
    assert "bỏ qua nếu không biết mã model chính xác" in manual_model["description"]


@pytest.mark.anyio
async def test_sse_runs_real_graph_and_mcp_without_leaking_intermediate_text(
    monkeypatch, client
):
    monkeypatch.setattr(
        import_module(f"app.mcp.tools.{LOOKUP}"),
        "execute_hybrid_rrf_search",
        AsyncMock(
            return_value=[
                {
                    **SOURCE,
                    "metadata": {**SOURCE, "section_title": "Drainage"},
                    "content": "OE: blockage.\nWarning: disconnect power.\nWarning: close water valve.",
                }
            ]
        ),
    )
    monkeypatch.setattr(
        import_module(f"app.mcp.tools.{MANUAL}"),
        "execute_hybrid_rrf_search",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        import_module(f"app.mcp.tools.{WARRANTY}"),
        "execute_hybrid_rrf_search",
        AsyncMock(side_effect=RuntimeError("private diagnostics")),
    )

    def rounds(messages):
        results = [
            json.loads(message.content)
            for message in messages
            if isinstance(message, ToolMessage)
        ]
        if not results:
            return [
                AIMessageChunk(
                    content="INTERNAL PLAN",
                    tool_call_chunks=[
                        tool_call(LOOKUP, {"error_code": "OE"}, 0),
                        tool_call(MANUAL, {"query": "PRIVATE ARG"}, 1),
                        tool_call(
                            WARRANTY, {"product_model": "WM", "query": "coverage"}, 2
                        ),
                        tool_call(PROPOSE, DRAFT, 3),
                        tool_call(
                            "create_support_ticket", {"confirmation_id": "forged"}, 4
                        ),
                    ],
                )
            ]
        assert results[4] == {"status": "error"}
        assert len(results) == 5
        return [AIMessageChunk(content="Final"), AIMessageChunk(content=" answer")]

    fake_llm(monkeypatch, rounds)
    monkeypatch.setitem(
        app.dependency_overrides,
        get_agent_service,
        lambda: h_agent.HAgentService(Settings()),
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_settings,
        lambda: Settings(ticket_dispatch_secret=DISPATCH_SECRET),
    )
    response = await client.post(
        "/api/v1/chat/stream",
        json={"query": "Drainage issue"},
        headers={"Authorization": f"Bearer {DISPATCH_SECRET}"},
    )
    events = sse_events(response)
    assert [name for name, _ in events] == [
        "token",
        "token",
        "citation",
        "safety_warning",
        "suggested_action",
        "mcp_tool_logs",
        "timing",
        "done",
    ]
    assert [data for name, data in events if name == "token"] == [
        {"content": "Final", "token": "Final"},
        {"content": " answer", "token": " answer"},
    ]
    data = dict(events)
    assert data["citation"]["citations"][0].items() >= SOURCE.items()
    assert data["safety_warning"] == {
        "safety_warning": "Warning: disconnect power.\nWarning: close water valve."
    }
    assert data["suggested_action"] == {"action": "create_ticket", "payload": DRAFT}
    assert data["mcp_tool_logs"] == {
        "logs": [
            {"tool": LOOKUP, "status": "ok"},
            {"tool": MANUAL, "status": "no_result"},
            {"tool": WARRANTY, "status": "error"},
            {"tool": PROPOSE, "status": "ok"},
        ]
    }
    assert "Tôi không tìm thấy thông tin phù hợp" not in response.text
    assert all(
        raw not in response.text
        for raw in (
            "INTERNAL PLAN",
            "PRIVATE ARG",
            "private diagnostics",
            "forged",
            "STUB",
        )
    )


@pytest.mark.anyio
async def test_ticket_proposal_does_not_get_replaced_by_no_source_fallback():
    service = h_agent.HAgentService(Settings())
    result = await service._respond_node(
        {
            "metadata": {
                "response_content": "Đã chuẩn bị đề xuất hỗ trợ kỹ thuật.",
                "stream_chunks": ["Đã chuẩn bị đề xuất hỗ trợ kỹ thuật."],
                "result_model": "test",
                "suggested_action": {"action": "create_ticket", "payload": DRAFT},
                "citations": [],
                "safety_notes": [],
            }
        }
    )

    assert result["response"] == "Đã chuẩn bị đề xuất hỗ trợ kỹ thuật."
    assert "Tôi không tìm thấy thông tin phù hợp" not in result["response"]
    assert result["metadata"]["events"]["suggested_action"] == {
        "action": "create_ticket",
        "payload": DRAFT,
    }


@pytest.mark.anyio
async def test_stream_deduplicates_indexed_citations_and_normalized_safety_notes(
    monkeypatch, client
):
    search = AsyncMock(
        return_value=[
            {
                "content": "Warning: disconnect   power.\nWarning: disconnect power.",
                "metadata": SOURCE,
            }
        ]
    )
    monkeypatch.setattr(
        import_module(f"app.mcp.tools.{LOOKUP}"), "execute_hybrid_rrf_search", search
    )

    def rounds(messages):
        if not any(isinstance(message, ToolMessage) for message in messages):
            return [
                AIMessageChunk(
                    content="",
                    tool_call_chunks=[
                        tool_call(LOOKUP, {"error_code": "OE"}, 0),
                        tool_call(LOOKUP, {"error_code": "OE"}, 1),
                    ],
                )
            ]
        return [
            AIMessageChunk(
                content=[
                    {"type": "reasoning", "reasoning": "INTERNAL REASONING"},
                    {"type": "text", "text": "Grounded answer"},
                ]
            )
        ]

    fake_llm(monkeypatch, rounds)
    monkeypatch.setitem(
        app.dependency_overrides,
        get_agent_service,
        lambda: h_agent.HAgentService(Settings()),
    )
    response = await client.post("/api/v1/chat/stream", json={"query": "Help"})
    events = dict(sse_events(response))
    assert events["token"]["content"] == "Grounded answer"
    assert "INTERNAL REASONING" not in response.text
    assert len(events["citation"]["citations"]) == 1
    assert events["safety_warning"] == {"safety_warning": "Warning: disconnect power."}


@pytest.mark.anyio
async def test_stream_does_not_publish_technical_guidance_without_indexed_sources(
    monkeypatch, client
):
    fake_llm(monkeypatch, lambda _: [AIMessageChunk(content="Invented repair steps")])
    monkeypatch.setitem(
        app.dependency_overrides,
        get_agent_service,
        lambda: h_agent.HAgentService(Settings()),
    )
    response = await client.post("/api/v1/chat/stream", json={"query": "Help"})
    events = dict(sse_events(response))
    assert "Invented repair steps" not in response.text
    assert "không tìm thấy" in events["token"]["content"]
    assert "citation" not in events
    assert events["done"] == {"status": "completed"}


@pytest.mark.anyio
async def test_round_limit_does_not_publish_unfinished_tool_prose(monkeypatch, client):
    monkeypatch.setattr(workflow, "MAX_TOOL_ROUNDS", 1)
    fake_llm(
        monkeypatch,
        lambda _: [
            AIMessageChunk(
                content="NOT FINAL", tool_call_chunks=[tool_call(PROPOSE, DRAFT, 0)]
            )
        ],
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_agent_service,
        lambda: h_agent.HAgentService(Settings()),
    )
    response = await client.post("/api/v1/chat/stream", json={"query": "Help"})
    assert [event for event, _ in sse_events(response)] == ["error"]
    assert "NOT FINAL" not in response.text


@pytest.mark.anyio
async def test_invalid_tool_call_does_not_publish_provider_prose(monkeypatch, client):
    fake_llm(
        monkeypatch,
        lambda _: [
            AIMessageChunk(
                content="MALFORMED PROVIDER PLAN",
                invalid_tool_calls=[
                    {"name": PROPOSE, "args": "{", "id": "bad", "error": "invalid JSON"}
                ],
            )
        ],
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_agent_service,
        lambda: h_agent.HAgentService(Settings()),
    )
    response = await client.post("/api/v1/chat/stream", json={"query": "Help"})
    assert [event for event, _ in sse_events(response)] == ["error"]
    assert "MALFORMED PROVIDER PLAN" not in response.text


@pytest.mark.anyio
async def test_stream_turn_timeout_cancels_provider(monkeypatch, client):
    stopped = asyncio.Event()

    class Model:
        def bind_tools(self, tools):
            return self

        async def astream(self, messages):
            try:
                await asyncio.Future()
                yield AIMessageChunk(content="not reached")
            finally:
                stopped.set()

    monkeypatch.setattr(workflow, "_create_llm", lambda *_, **__: Model())
    monkeypatch.setattr(h_agent, "CHAT_TURN_TIMEOUT_SECONDS", 0.1, raising=False)
    monkeypatch.setitem(
        app.dependency_overrides,
        get_agent_service,
        lambda: h_agent.HAgentService(Settings()),
    )
    response = await asyncio.wait_for(
        client.post("/api/v1/chat/stream", json={"query": "Help"}), timeout=2
    )
    assert [event for event, _ in sse_events(response)] == ["error"]
    assert stopped.is_set()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("path", "credential", "trusted"),
    [
        ("/chat/stream", DISPATCH_SECRET, False),
        ("/api/v1/chat/stream", None, False),
        ("/api/v1/chat/stream", "invalid", False),
        ("/api/v1/chat/stream", DISPATCH_SECRET, True),
    ],
)
async def test_tool_logs_require_authenticated_backend_and_are_bounded(
    monkeypatch, client, path, credential, trusted
):
    def rounds(messages):
        if not any(isinstance(message, ToolMessage) for message in messages):
            return [
                AIMessageChunk(
                    content="",
                    tool_call_chunks=[tool_call(PROPOSE, DRAFT, i) for i in range(22)],
                )
            ]
        return [AIMessageChunk(content="Final")]

    fake_llm(monkeypatch, rounds)
    monkeypatch.setitem(
        app.dependency_overrides,
        get_agent_service,
        lambda: h_agent.HAgentService(Settings()),
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_settings,
        lambda: Settings(ticket_dispatch_secret=DISPATCH_SECRET),
    )
    headers = {"Authorization": f"Bearer {credential}"} if credential else {}
    events = dict(
        sse_events(await client.post(path, json={"query": "Help"}, headers=headers))
    )
    assert events["done"] == {"status": "completed"}
    if trusted:
        assert events["mcp_tool_logs"] == {
            "logs": [{"tool": PROPOSE, "status": "ok"}] * 20
        }
    else:
        assert "mcp_tool_logs" not in events
        assert "suggested_action" not in events
