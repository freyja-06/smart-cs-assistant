"""Contract tests for W2-TV1-T2.3: four deterministic MCP tool stubs."""

import json
from dataclasses import replace

import pytest
from app.mcp.server import (
    MCP_TOOLS_REGISTRY,
    call_mcp_tool,
    get_mcp_tool_schemas,
    list_mcp_tool_names,
)
from app.mcp.tools.check_warranty_policy import (
    CheckWarrantyPolicyInput,
    WarrantyPolicyChunk,
    check_warranty_policy,
)
from app.mcp.tools.create_support_ticket import (
    CreateSupportTicketInput,
    CreateTicketResult,
    create_support_ticket,
)
from app.mcp.tools.lookup_error_code import (
    ErrorCodeLookupResult,
    LookupErrorCodeInput,
    lookup_error_code,
)
from app.mcp.tools.search_user_manuals import (
    ManualSearchResult,
    SearchUserManualsInput,
    search_user_manuals,
)
from pydantic import TypeAdapter, ValidationError

TICKET_ARGUMENTS = {
    "conversation_id": "conv-12345",
    "product_model": "T2310VBTN",
    "error_code": "E10",
    "issue_description": "Máy báo lỗi E10 liên tục dù nước vẫn mạnh",
    "steps_already_tried": "Đã mở vòi nước và vệ sinh lưới lọc van cấp",
}


def test_mcp_server_registers_all_four_tools():
    assert list_mcp_tool_names() == [
        "search_user_manuals",
        "lookup_error_code",
        "check_warranty_policy",
        "create_support_ticket",
    ]
    schemas = get_mcp_tool_schemas()
    assert len(schemas) == 4
    assert [schema["name"] for schema in schemas] == list_mcp_tool_names()
    assert [schema["output_schema"]["type"] for schema in schemas] == [
        "array",
        "object",
        "array",
        "object",
    ]
    for schema in schemas:
        assert schema["description"]
        assert schema["input_schema"]["type"] == "object"
        assert schema["requires_user_confirmation"] == (
            schema["name"] == "create_support_ticket"
        )
    assert json.loads(json.dumps(schemas, ensure_ascii=False)) == schemas


@pytest.mark.anyio
async def test_search_user_manuals_stub_and_schema():
    params = SearchUserManualsInput(
        query="Cách vệ sinh lưới lọc cặn máy giặt", product_model="T2310VBTN"
    )
    assert params.doc_type == "manual"
    assert params.top_k == 5
    results = await search_user_manuals(params)
    assert results == await search_user_manuals(params)
    assert len(results) >= 1
    first = results[0]
    assert isinstance(first, ManualSearchResult)
    assert first.file_name == "Manual_T2310VBTN.pdf"
    assert first.page_number >= 1
    assert first.section_title
    assert "STUB" in first.content
    assert 0.0 <= first.similarity_score <= 1.0


@pytest.mark.anyio
async def test_manual_search_honors_top_k_and_sanitizes_model_filename():
    results = await search_user_manuals(
        SearchUserManualsInput(query="Lắp đặt", product_model="CU/CS-XU9BKH-8", top_k=1)
    )
    assert len(results) == 1
    assert results[0].file_name == "Manual_CU_CS-XU9BKH-8.pdf"


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"query": ""},
        {"query": "hướng dẫn", "top_k": 0},
        {"query": "hướng dẫn", "top_k": -1},
        {"query": "hướng dẫn", "top_k": 21},
        {"query": "hướng dẫn", "doc_type": "invalid_type"},
    ],
)
def test_search_user_manuals_rejects_invalid_input(arguments):
    with pytest.raises(ValidationError):
        SearchUserManualsInput.model_validate(arguments)


@pytest.mark.anyio
async def test_lookup_error_code_stub_and_schema():
    params = LookupErrorCodeInput(
        error_code=" e10 ",
        product_model="T2310VBTN",
        symptom_description="Máy không cấp nước vào lồng giặt",
    )
    result = await lookup_error_code(params)
    assert isinstance(result, ErrorCodeLookupResult)
    assert result == await lookup_error_code(params)
    assert "E10" in result.cause
    assert "STUB" in result.cause
    assert result.steps
    assert result.safety_notes
    assert result.source.file_name == "Manual_T2310VBTN.pdf"
    assert result.source.page_number >= 1


@pytest.mark.anyio
async def test_check_warranty_policy_stub_and_schema():
    params = CheckWarrantyPolicyInput(
        product_model="CU/CS-XU9BKH-8", query="Thời hạn bảo hành máy nén?"
    )
    chunks = await check_warranty_policy(params)
    assert chunks == await check_warranty_policy(params)
    assert len(chunks) >= 1
    assert isinstance(chunks[0], WarrantyPolicyChunk)
    assert chunks[0].page_number >= 1
    assert "CU/CS-XU9BKH-8" in chunks[0].content
    assert all("STUB" in chunk.content for chunk in chunks)


@pytest.mark.anyio
async def test_create_support_ticket_stub_and_schema():
    params = CreateSupportTicketInput.model_validate(TICKET_ARGUMENTS)
    result = await create_support_ticket(params)
    assert isinstance(result, CreateTicketResult)
    assert result == await create_support_ticket(params)
    assert result.status == "open"
    assert result.ticket_id.startswith("ticket-stub-")


@pytest.mark.parametrize(
    ("input_model", "arguments"),
    [
        (LookupErrorCodeInput, {}),
        (LookupErrorCodeInput, {"error_code": ""}),
        (CheckWarrantyPolicyInput, {"product_model": "T2310VBTN"}),
        (CheckWarrantyPolicyInput, {"product_model": "", "query": "bảo hành"}),
        (CheckWarrantyPolicyInput, {"product_model": "T2310VBTN", "query": ""}),
        (CreateSupportTicketInput, {}),
        (CreateSupportTicketInput, {**TICKET_ARGUMENTS, "conversation_id": ""}),
        (CreateSupportTicketInput, {**TICKET_ARGUMENTS, "product_model": ""}),
        (CreateSupportTicketInput, {**TICKET_ARGUMENTS, "issue_description": ""}),
        (CreateSupportTicketInput, {**TICKET_ARGUMENTS, "steps_already_tried": ""}),
    ],
)
def test_other_tools_reject_missing_or_empty_required_fields(input_model, arguments):
    with pytest.raises(ValidationError):
        input_model.model_validate(arguments)


@pytest.mark.anyio
async def test_call_mcp_tool_dispatcher_returns_serialized_dict():
    output = await call_mcp_tool(
        "lookup_error_code", {"error_code": "OE", "product_model": "F2515SNTG"}
    )
    assert isinstance(output, dict)
    assert "OE" in output["cause"]
    assert output["steps"]
    assert output["safety_notes"]
    assert output["source"]["page_number"] >= 1
    assert json.loads(json.dumps(output)) == output
    with pytest.raises(KeyError, match="Unknown MCP tool"):
        await call_mcp_tool("non_existent_tool", {})


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("tool_name", "arguments", "output_type"),
    [
        ("search_user_manuals", {"query": "Lắp đặt"}, list[ManualSearchResult]),
        (
            "check_warranty_policy",
            {"product_model": "T2310VBTN", "query": "Bảo hành"},
            list[WarrantyPolicyChunk],
        ),
        ("create_support_ticket", TICKET_ARGUMENTS, CreateTicketResult),
    ],
)
async def test_dispatcher_serializes_list_and_confirmed_ticket_outputs(
    tool_name, arguments, output_type
):
    output = await call_mcp_tool(tool_name, arguments, user_confirmed=True)
    assert TypeAdapter(output_type).validate_python(output)
    assert json.loads(json.dumps(output)) == output


@pytest.mark.anyio
async def test_dispatcher_validates_input_before_invoking_handler(monkeypatch):
    async def must_not_run(params):
        pytest.fail("Invalid input reached handler")

    spec = MCP_TOOLS_REGISTRY["lookup_error_code"]
    monkeypatch.setitem(
        MCP_TOOLS_REGISTRY, spec.name, replace(spec, handler=must_not_run)
    )
    with pytest.raises(ValidationError):
        await call_mcp_tool("lookup_error_code", {})


@pytest.mark.anyio
@pytest.mark.parametrize(
    "arguments", [TICKET_ARGUMENTS, {**TICKET_ARGUMENTS, "user_confirmed": True}]
)
async def test_ticket_dispatch_requires_trusted_confirmation(arguments, monkeypatch):
    async def must_not_run(params):
        pytest.fail("Unconfirmed ticket creation reached handler")

    spec = MCP_TOOLS_REGISTRY["create_support_ticket"]
    monkeypatch.setitem(
        MCP_TOOLS_REGISTRY, spec.name, replace(spec, handler=must_not_run)
    )
    with pytest.raises(PermissionError, match="confirmation"):
        await call_mcp_tool("create_support_ticket", arguments)
    with pytest.raises(PermissionError, match="confirmation"):
        await call_mcp_tool("create_support_ticket", arguments, user_confirmed=False)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("tool_name", "arguments", "mutation"),
    [
        ("lookup_error_code", {"error_code": "E10"}, "steps"),
        ("lookup_error_code", {"error_code": "E10"}, "page_number"),
        ("search_user_manuals", {"query": "Vệ sinh"}, "page_number"),
        (
            "check_warranty_policy",
            {"product_model": "T2310VBTN", "query": "Bảo hành"},
            "page_number",
        ),
        ("create_support_ticket", TICKET_ARGUMENTS, "status"),
    ],
)
async def test_dispatcher_revalidates_mutated_model_outputs(
    tool_name, arguments, mutation, monkeypatch
):
    spec = MCP_TOOLS_REGISTRY[tool_name]
    result = await spec.handler(spec.input_model.model_validate(arguments))
    if mutation == "steps":
        result.steps.clear()
    elif mutation == "status":
        result.status = "closed"
    elif isinstance(result, list):
        result[0].page_number = 0
    else:
        result.source.page_number = 0

    async def mutated_output(params):
        return result

    monkeypatch.setitem(
        MCP_TOOLS_REGISTRY, spec.name, replace(spec, handler=mutated_output)
    )
    with pytest.raises(ValidationError):
        await call_mcp_tool(tool_name, arguments, user_confirmed=True)


@pytest.mark.anyio
async def test_dispatcher_rejects_malformed_handler_output(monkeypatch):
    async def invalid_output(params):
        return {"cause": "Missing required steps, safety_notes and source"}

    spec = MCP_TOOLS_REGISTRY["lookup_error_code"]
    monkeypatch.setitem(
        MCP_TOOLS_REGISTRY, spec.name, replace(spec, handler=invalid_output)
    )
    with pytest.raises(ValidationError):
        await call_mcp_tool("lookup_error_code", {"error_code": "E10"})
