import pytest

pytest.skip(
    "Replaced by deterministic pipeline tests in Phases 1-4",
    allow_module_level=True,
)
import json  # noqa: E402
from unittest.mock import AsyncMock, Mock  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
from app.config import Settings  # noqa: E402
from app.core.dependencies import get_agent_service  # noqa: E402
from app.main import app  # noqa: E402
from app.services.agents.graph import workflow  # noqa: E402
from app.services.agents.h_agent import HAgentService  # noqa: E402
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage  # noqa: E402


def provider_error(status, headers=None):
    request = httpx.Request("POST", "https://fixture.invalid/chat/completions")
    response = httpx.Response(status, headers=headers, request=request)
    return httpx.HTTPStatusError(
        "private upstream detail", request=request, response=response
    )


class Provider:
    def __init__(self, outcomes):
        self.call = AsyncMock(side_effect=outcomes)

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        return await self.call(messages)

    async def astream(self, messages):
        yield AIMessageChunk(content="discard this partial reply")
        yield await self.call(messages)


def install_agent(monkeypatch, **settings):
    agent = HAgentService(Settings(_env_file=None, **settings))
    monkeypatch.setitem(app.dependency_overrides, get_agent_service, lambda: agent)
    return agent


def parse_events(response):
    return [
        (lines[0][7:], json.loads(lines[1][6:]))
        for frame in response.text.replace("\r\n", "\n").split("\n\n")
        if (lines := frame.splitlines()) and lines[0].startswith("event: ")
    ]


def test_infer_product_model_rejects_words_and_truncates_explicit_values():
    assert (
        workflow._infer_product_model({"current_message": "lò MICROWAVE SERVICE"})
        is None
    )
    assert (
        workflow._infer_product_model({"product_model": "  HD9252/90 "}) == "HD9252/90"
    )
    long_model = "X" * 120
    assert workflow._infer_product_model({"product_model": long_model}) == "X" * 100


def test_missed_manual_call_recognizes_vietnamese_device_terms():
    result = workflow._missed_manual_call(
        {"current_message": "Lò vi sóng Panasonic không hoạt động"}
    )
    assert result is not None
    assert result.tool_calls[0]["name"] == "search_user_manuals"


def test_broaden_empty_error_lookup_preserves_code_brand_and_model():
    metadata = {
        "current_message": "Nồi chiên Philips HD9252/90 báo F04",
        "mcp_tool_logs": [{"tool": "lookup_error_code", "status": "no_result"}],
        "last_tool_name": "lookup_error_code",
        "last_tool_args": {
            "error_code": "F04",
            "product_model": "HD9252/90",
        },
    }
    result = workflow._broaden_empty_retrieval_call(metadata)
    assert result is not None
    assert result.tool_calls[0]["name"] == "search_user_manuals"
    assert result.tool_calls[0]["args"] == {
        "query": "bảng mã lỗi xử lý sự cố F04",
        "product_model": "HD9252/90",
        "brand": "Philips",
    }


def test_missed_out_of_scope_ticket_call_handles_commercial_and_unknown_products():
    commercial = workflow._missed_out_of_scope_ticket_call(
        {"current_message": "Nồi Philips hiện giá bao nhiêu và có khuyến mãi gì?"}
    )
    unknown = workflow._missed_out_of_scope_ticket_call(
        {
            "current_message": "Lò vi sóng Panasonic NN-ST34H có dung tích bao nhiêu lít?",
            "mcp_tool_logs": [{"tool": "search_user_manuals", "status": "no_result"}],
        }
    )
    assert commercial is not None
    assert unknown is not None
    assert commercial.tool_calls[0]["name"] == "propose_support_ticket"
    assert unknown.tool_calls[0]["name"] == "propose_support_ticket"


def test_warranty_scope_key_distinguishes_unlisted_and_all_brand_queries():
    assert workflow._warranty_scope_key("Sony có chính sách bảo hành thế nào?") != (
        workflow._warranty_scope_key("Xiaomi có chính sách bảo hành thế nào?")
    )
    assert workflow._warranty_scope_key("Sony có chính sách bảo hành thế nào?") != (
        workflow._warranty_scope_key("Những trường hợp bảo hành của các hãng")
    )


def test_workflow_llm_cache_key_separates_provider_endpoints_and_credentials():
    primary = Settings(
        _env_file=None,
        other_api_key="primary-key",
        other_base_url="https://primary.example/v1",
    )
    rotated = primary.model_copy(update={"other_api_key": "rotated-key"})
    fallback = rotated.model_copy(
        update={"other_base_url": "https://fallback.example/v1"}
    )

    assert workflow._llm_cache_key(primary, None, 0.0) != workflow._llm_cache_key(
        rotated, None, 0.0
    )
    assert workflow._llm_cache_key(rotated, None, 0.0) != workflow._llm_cache_key(
        fallback, None, 0.0
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("  BẢO HÀNH?! ", "chính sách bảo hành chung hay kiểm tra"),
        (
            "Xin chào, bạn có thể hỗ trợ tôi những vấn đề gì về thiết bị gia dụng?",
            "thiết bị gia dụng",
        ),
        ("Thời tiết hôm nay thế nào?", "ngoài phạm vi"),
    ],
)
async def test_fixed_responses_skip_model_and_tools(
    client, monkeypatch, query, expected
):
    install_agent(monkeypatch)
    factory = Mock(side_effect=AssertionError("must not call provider"))
    monkeypatch.setattr(workflow, "_create_llm", factory)
    response = await client.post("/api/v1/chat", json={"message": query})
    assert response.status_code == 200
    assert expected in response.json()["answer"]
    stream = await client.post("/api/v1/chat/stream", json={"message": query})
    events = parse_events(stream)
    assert [name for name, _ in events] == ["token", "timing", "done"]
    assert events[0][1]["content"] == response.json()["answer"]
    factory.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("error", "http_status", "code", "attempts"),
    [
        (lambda: provider_error(503), 502, "LLM_ERROR", 2),
        (lambda: provider_error(429, {"Retry-After": "120"}), 429, "RATE_LIMITED", 1),
        (lambda: provider_error(401), 502, "LLM_ERROR", 1),
        (lambda: TimeoutError("private upstream detail"), 504, "LLM_TIMEOUT", 2),
    ],
)
async def test_provider_failure_contract(
    client, monkeypatch, caplog, error, http_status, code, attempts
):
    provider = Provider([error() for _ in range(2 * attempts)])
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    install_agent(monkeypatch)
    body = {"message": "Philips bảo hành mấy năm?"}
    response = await client.post("/api/v1/chat", json=body)
    assert response.status_code == http_status
    assert response.json()["error"] == code
    assert "private upstream detail" not in response.text
    assert provider.call.await_count == attempts
    stream = await client.post("/api/v1/chat/stream", json=body)
    assert stream.status_code == 200
    events = parse_events(stream)
    assert [name for name, _ in events] == ["error"]
    assert events[0][1]["code"] == code
    assert "private upstream detail" not in stream.text
    assert provider.call.await_count == 2 * attempts
    assert any(
        record.message == "Chat stream provider failure"
        and getattr(record, "error_code", None) == code
        and getattr(record, "exception_type", None) == "LLMProviderError"
        for record in caplog.records
    )


@pytest.mark.anyio
async def test_scoped_warranty_prefetches_evidence_before_generation(
    client, monkeypatch
):
    provider = Provider([AIMessage(content="Chính sách được nêu trong tài liệu.")])
    source = {
        "content": "Philips warranty policy.",
        "file_name": "philips.pdf",
        "page_number": 11,
        "doc_type": "warranty_policy",
    }
    tool = AsyncMock(return_value=[source])
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)

    response = await client.post(
        "/api/v1/chat", json={"message": "Philips có chính sách bảo hành thế nào?"}
    )

    assert response.status_code == 200
    tool.assert_awaited_once_with(
        "check_warranty_policy", {"query": "Philips có chính sách bảo hành thế nào?"}
    )
    assert response.json()["citations"][0]["file_name"] == "philips.pdf"


@pytest.mark.anyio
async def test_all_brands_warranty_prefetches_each_indexed_brand_scope(
    client, monkeypatch
):
    provider = Provider([AIMessage(content="Các trường hợp được nêu theo từng hãng.")])
    sources = [
        {
            "content": "LG policy exclusions.",
            "file_name": "LG.docx",
            "page_number": 1,
            "doc_type": "warranty_policy",
        },
        {
            "content": "Philips policy exclusions.",
            "file_name": "philips.pdf",
            "page_number": 11,
            "doc_type": "warranty_policy",
        },
    ]
    tool = AsyncMock(return_value=sources)
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)

    response = await client.post(
        "/api/v1/chat",
        json={
            "message": (
                "Những trường hợp không được bảo hành của các thiết bị "
                "thuộc các hãng"
            )
        },
    )

    assert response.status_code == 200
    tool.assert_awaited_once_with(
        "check_warranty_policy",
        {
            "query": (
                "Những trường hợp không được bảo hành của các thiết bị "
                "thuộc các hãng"
            )
        },
    )
    assert {item["file_name"] for item in response.json()["citations"]} == {
        "LG.docx",
        "philips.pdf",
    }


@pytest.mark.anyio
async def test_explicit_brand_scope_rejects_conflicting_followup_tool_call(
    client, monkeypatch
):
    original = "Sony có chính sách bảo hành thế nào?"
    provider = Provider(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "check_warranty_policy",
                        "args": {"query": "LG bảo hành"},
                        "id": "conflicting-warranty",
                    }
                ],
            ),
            AIMessage(content="Đã tra cứu trong phạm vi Sony."),
        ]
    )
    source = {
        "content": "Warranty evidence.",
        "file_name": "Sony.pdf",
        "page_number": 1,
        "doc_type": "warranty_policy",
    }
    tool = AsyncMock(return_value=[source])
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)

    response = await client.post("/api/v1/chat", json={"message": original})

    assert response.status_code == 200
    tool.assert_awaited_once_with("check_warranty_policy", {"query": original})


@pytest.mark.anyio
async def test_all_brands_scope_is_preserved_for_followup_tool_call(
    client, monkeypatch
):
    original = "Những trường hợp không được bảo hành của các hãng"
    provider = Provider(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "check_warranty_policy",
                        "args": {
                            "query": "LG bảo hành",
                            "product_model": "T2310VBTN",
                        },
                        "id": "narrowed-warranty",
                    }
                ],
            ),
            AIMessage(content="Đã trả lời theo từng hãng."),
        ]
    )
    source = {
        "content": "Warranty evidence.",
        "file_name": "LG.docx",
        "page_number": 1,
        "doc_type": "warranty_policy",
    }
    tool = AsyncMock(return_value=[source])
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)

    response = await client.post("/api/v1/chat", json={"message": original})

    assert response.status_code == 200
    tool.assert_awaited_once_with("check_warranty_policy", {"query": original})


@pytest.mark.anyio
async def test_unlisted_brand_warranty_prefetch_ignores_other_brand_model_context(
    client, monkeypatch
):
    provider = Provider([AIMessage(content="Chưa có tài liệu Sony trong kho.")])
    tool = AsyncMock(
        return_value=[
            {
                "content": "Warranty evidence.",
                "file_name": "LG.docx",
                "page_number": 1,
                "doc_type": "warranty_policy",
            }
        ]
    )
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)

    response = await client.post(
        "/api/v1/chat",
        json={
            "message": "Sony có chính sách bảo hành thế nào?",
            "history": [
                {"role": "user", "content": "Tôi đang dùng máy giặt LG T2310VBTN."}
            ],
        },
    )

    assert response.status_code == 200
    tool.assert_awaited_once_with(
        "check_warranty_policy",
        {"query": "Sony có chính sách bảo hành thế nào?"},
    )


@pytest.mark.anyio
async def test_all_brands_warranty_prefetch_ignores_recent_model_context(
    client, monkeypatch
):
    provider = Provider([AIMessage(content="Đã tra cứu theo từng hãng.")])
    tool = AsyncMock(
        return_value=[
            {
                "content": "Warranty evidence.",
                "file_name": "LG.docx",
                "page_number": 1,
                "doc_type": "warranty_policy",
            }
        ]
    )
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)

    response = await client.post(
        "/api/v1/chat",
        json={
            "message": "Những trường hợp không được bảo hành của các hãng",
            "history": [
                {"role": "user", "content": "Tôi đang dùng máy giặt LG T2310VBTN."}
            ],
        },
    )

    assert response.status_code == 200
    tool.assert_awaited_once_with(
        "check_warranty_policy",
        {"query": "Những trường hợp không được bảo hành của các hãng"},
    )


@pytest.mark.anyio
async def test_warranty_prefetch_uses_recent_model_context(client, monkeypatch):
    provider = Provider(
        [AIMessage(content="Cần thêm ngày mua và tình trạng máy để đánh giá.")]
    )
    tool = AsyncMock(
        return_value=[
            {
                "content": "Chính sách LG",
                "file_name": "LG.docx",
                "page_number": 1,
                "doc_type": "warranty_policy",
            }
        ]
    )
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)

    response = await client.post(
        "/api/v1/chat",
        json={
            "message": "Nếu không khắc phục được thì có được bảo hành không?",
            "history": [
                {"role": "user", "content": "Tôi đang sử dụng máy giặt LG T2310VBTN."},
                {"role": "assistant", "content": "Lỗi IE liên quan đến cấp nước."},
            ],
        },
    )

    assert response.status_code == 200
    tool.assert_awaited_once_with(
        "check_warranty_policy",
        {
            "query": "Nếu không khắc phục được thì có được bảo hành không?",
            "product_model": "T2310VBTN",
        },
    )


@pytest.mark.anyio
async def test_empty_warranty_result_uses_recent_context_for_one_broader_query(
    client, monkeypatch
):
    provider = Provider(
        [
            AIMessage(content="Chưa tìm thấy tài liệu."),
            AIMessage(content="Có thể tham khảo chính sách LG trong tài liệu."),
        ]
    )
    source = {
        "content": "Chính sách bảo hành LG.",
        "file_name": "LG.docx",
        "page_number": 1,
        "doc_type": "warranty_policy",
    }
    tool = AsyncMock(side_effect=[[], [source]])
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)

    response = await client.post(
        "/api/v1/chat",
        json={
            "message": "Nếu không khắc phục được thì có được bảo hành không?",
            "history": [
                {"role": "user", "content": "Tôi đang sử dụng máy giặt LG T2310VBTN."},
                {"role": "assistant", "content": "Lỗi IE liên quan đến cấp nước."},
            ],
        },
    )

    assert response.status_code == 200
    assert tool.await_args_list[1].args == (
        "check_warranty_policy",
        {
            "query": (
                "Nếu không khắc phục được thì có được bảo hành không? "
                "Tôi đang sử dụng máy giặt LG T2310VBTN."
            ),
            "product_model": "T2310VBTN",
        },
    )
    assert response.json()["citations"][0]["file_name"] == "LG.docx"


@pytest.mark.anyio
async def test_unrequested_manual_retrieval_precedes_no_source_fallback(
    client, monkeypatch
):
    provider = Provider(
        [
            AIMessage(content="Không có nguồn trong lượt đầu."),
            AIMessage(content="Hãy kiểm tra nguồn nước và bộ lọc."),
        ]
    )
    tool = AsyncMock(
        return_value=[
            {
                "content": "Kiểm tra nguồn nước và bộ lọc.",
                "file_name": "manual.pdf",
                "page_number": 4,
                "doc_type": "manual",
            }
        ]
    )
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)

    response = await client.post(
        "/api/v1/chat", json={"message": "Máy giặt không hoạt động."}
    )

    assert response.status_code == 200
    tool.assert_awaited_once_with(
        "search_user_manuals", {"query": "Máy giặt không hoạt động."}
    )
    assert response.json()["answer"] == "Hãy kiểm tra nguồn nước và bộ lọc."
    assert response.json()["citations"][0]["file_name"] == "manual.pdf"


@pytest.mark.anyio
async def test_retry_discards_partial_attempt_and_pins_fallback(client, monkeypatch):
    source = {
        "content": "Bảo hành hai năm.",
        "file_name": "policy.pdf",
        "page_number": 3,
        "doc_type": "warranty_policy",
    }
    primary = Provider([provider_error(503), provider_error(503)])

    class Fallback(Provider):
        async def astream(self, messages):
            yield await self.call(messages)

    fallback = Fallback(
        [
            AIMessageChunk(
                content="",
                tool_call_chunks=[
                    {
                        "name": "check_warranty_policy",
                        "args": '{"query":"Philips bảo hành"}',
                        "id": "fallback-tool",
                        "index": 0,
                    }
                ],
            ),
            AIMessageChunk(content="Tài liệu nêu thời hạn hai năm."),
        ]
    )
    calls = []

    def factory(settings, model=None, temperature=None):
        calls.append((settings.llm_provider, model, temperature))
        return fallback if model == "fixture-fallback" else primary

    monkeypatch.setattr(workflow, "_create_llm", factory)
    monkeypatch.setattr(workflow, "call_mcp_tool", AsyncMock(return_value=[source]))
    install_agent(
        monkeypatch,
        llm_fallback_provider="ollama",
        llm_fallback_model="fixture-fallback",
    )
    response = await client.post(
        "/api/v1/chat/stream", json={"message": "Philips bảo hành mấy năm?"}
    )
    assert [name for name, _ in parse_events(response)] == [
        "token",
        "citation",
        "timing",
        "done",
    ]
    assert "discard this partial reply" not in response.text
    assert calls == [
        ("other", None, 0.0),
        ("ollama", "fixture-fallback", 0.0),
        ("ollama", "fixture-fallback", 0.3),
    ]
    assert primary.call.await_count == fallback.call.await_count == 2


def test_warranty_retry_does_not_reintroduce_history_model_for_explicit_brand():
    metadata = {
        "current_message": "Sony bảo hành thế nào?",
        "history": [{"role": "user", "content": "Máy giặt LG T2310VBTN."}],
        "last_tool_name": "check_warranty_policy",
        "last_tool_args": {"query": "Sony bảo hành"},
        "mcp_tool_logs": [{"tool": "check_warranty_policy", "status": "no_result"}],
    }

    retry = workflow._broaden_empty_retrieval_call(metadata)

    assert retry is not None
    assert retry.tool_calls[0]["args"] == {"query": "Sony bảo hành thế nào?"}


@pytest.mark.anyio
async def test_empty_manual_result_broadens_query_once_before_fallback(
    client, monkeypatch
):
    provider = Provider(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_user_manuals",
                        "args": {
                            "query": "chức năng chính",
                            "product_model": "T2310VBTN",
                        },
                        "id": "manual-narrow",
                    }
                ],
            ),
            AIMessage(content="Không tìm thấy kết quả."),
            AIMessage(content="Các chức năng được nêu trong tài liệu."),
        ]
    )
    source = {
        "content": "Các chức năng của máy giặt.",
        "file_name": "manual.pdf",
        "page_number": 19,
        "doc_type": "manual",
    }
    tool = AsyncMock(side_effect=[[], [source]])
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)

    response = await client.post(
        "/api/v1/chat",
        json={
            "message": "Máy giặt LG T2310VBTN có những chức năng chính nào?",
        },
    )

    assert response.status_code == 200
    assert tool.await_args_list[0].args == (
        "search_user_manuals",
        {
            "query": "chức năng chính",
            "product_model": "T2310VBTN",
            "brand": "LG",
        },
    )
    assert tool.await_args_list[1].args == (
        "search_user_manuals",
        {
            "query": "Máy giặt LG T2310VBTN có những chức năng chính nào?",
            "product_model": "T2310VBTN",
            "brand": "LG",
        },
    )
    assert response.json()["answer"] == "Các chức năng được nêu trong tài liệu."
    assert response.json()["citations"][0]["file_name"] == "manual.pdf"


@pytest.mark.anyio
async def test_retry_after_tool_keeps_evidence_and_does_not_repeat_tool(
    client, monkeypatch
):
    provider = Provider(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "check_warranty_policy",
                        "args": {"query": "Philips bảo hành"},
                        "id": "policy-tool",
                    }
                ],
            ),
            provider_error(429, {"Retry-After": "0"}),
            AIMessage(content="Chính sách bảo hành được nêu trong tài liệu."),
        ]
    )
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    tool = AsyncMock(
        return_value=[
            {
                "content": "Chính sách bảo hành",
                "file_name": "policy.pdf",
                "page_number": 1,
                "doc_type": "warranty_policy",
            }
        ]
    )
    monkeypatch.setattr(workflow, "call_mcp_tool", tool)
    install_agent(monkeypatch)
    response = await client.post(
        "/api/v1/chat", json={"message": "Philips bảo hành thế nào?"}
    )
    assert response.status_code == 200
    tool.assert_awaited_once()
    assert any(
        isinstance(message, ToolMessage) for message in provider.call.await_args.args[0]
    )
    assert response.json()["citations"][0]["file_name"] == "policy.pdf"


@pytest.mark.anyio
async def test_failed_tool_without_evidence_is_not_reported_as_empty_search(
    client, monkeypatch
):
    provider = Provider(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "check_warranty_policy",
                        "args": {"query": "Philips bảo hành"},
                        "id": "policy-tool",
                    }
                ],
            ),
            AIMessage(content="Không tìm thấy kết quả."),
        ]
    )
    monkeypatch.setattr(workflow, "_create_llm", lambda *a, **kw: provider)
    monkeypatch.setattr(
        workflow,
        "call_mcp_tool",
        AsyncMock(side_effect=TimeoutError("private tool detail")),
    )
    install_agent(monkeypatch)
    response = await client.post(
        "/api/v1/chat", json={"message": "Philips bảo hành thế nào?"}
    )
    assert response.status_code == 502
    assert response.json()["error"] == "MCP_TOOL_ERROR"
    assert "private tool detail" not in response.text
