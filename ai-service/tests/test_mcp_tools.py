"""Offline contract tests for indexed retrieval and model-safe MCP tools."""

import json
from dataclasses import replace
from importlib import import_module
from unittest.mock import AsyncMock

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

SOURCE = {
    "file_name": "Official.pdf",
    "page_number": 3,
    "doc_type": "manual",
    "section_title": "Drainage",
}
ROW = {
    "content": "OE: drain blockage.\n1. Clean the filter.\nWarning: disconnect power.",
    "metadata": SOURCE,
    "similarity_score": 0.91,
}
TICKET_DRAFT = {
    "subject": "Washer OE",
    "description": "No drainage",
    "error_code": "OE",
}


def test_mcp_server_exposes_only_model_safe_tools():
    assert list_mcp_tool_names() == [
        "search_user_manuals",
        "lookup_error_code",
        "check_warranty_policy",
        "propose_support_ticket",
    ]
    schemas = get_mcp_tool_schemas()
    assert [schema["name"] for schema in schemas] == list_mcp_tool_names()
    assert [schema["input_schema"]["type"] for schema in schemas] == [
        "object",
        "object",
        "object",
        "object",
    ]
    assert schemas[-1]["input_schema"]["required"] == ["subject", "description"]
    assert json.loads(json.dumps(schemas, ensure_ascii=False)) == schemas


@pytest.mark.anyio
async def test_search_user_manuals_returns_only_indexed_provenance(monkeypatch):
    search = AsyncMock(return_value=[ROW, {"content": "untrusted", "metadata": {}}])
    monkeypatch.setattr(
        import_module("app.mcp.tools.search_user_manuals"),
        "execute_hybrid_rrf_search",
        search,
    )

    result = await search_user_manuals(
        SearchUserManualsInput(query="drain", product_model="WM")
    )

    assert result == [
        ManualSearchResult(**SOURCE, content=ROW["content"], similarity_score=0.91)
    ]
    search.assert_awaited_once()
    assert search.await_args.kwargs["doc_type"] == "manual"
    assert search.await_args.kwargs["product_model"] == "WM"


@pytest.mark.anyio
async def test_lookup_error_code_is_grounded_and_returns_none_without_indexed_source(
    monkeypatch,
):
    module = import_module("app.mcp.tools.lookup_error_code")
    search = AsyncMock(
        return_value=[
            {
                **ROW,
                "metadata": {**SOURCE, "section_title": "OE"},
                "content": "OE means drain blockage.\n1. Clean the filter.\nWarning: disconnect power.",
            }
        ]
    )
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    result = await lookup_error_code(LookupErrorCodeInput(error_code=" oe "))

    assert isinstance(result, ErrorCodeLookupResult)
    assert result.source.file_name == "Official.pdf"
    assert result.source.page_number == 3
    assert result.steps == ["Clean the filter."]
    assert result.safety_notes == ["Warning: disconnect power."]
    assert result.citations[0].doc_type == "manual"

    search.return_value = [{"content": ROW["content"], "metadata": {}}]
    assert await lookup_error_code(LookupErrorCodeInput(error_code="OE")) is None


@pytest.mark.anyio
async def test_warranty_search_discards_rows_without_indexed_provenance(monkeypatch):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(
        return_value=[
            {**ROW, "metadata": {**SOURCE, "doc_type": "warranty_policy"}},
            {"content": "not indexed", "metadata": {}},
        ]
    )
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    result = await check_warranty_policy(
        CheckWarrantyPolicyInput(product_model="WM", query="coverage")
    )

    assert result == [
        WarrantyPolicyChunk(
            content=ROW["content"],
            file_name="Official.pdf",
            page_number=3,
            doc_type="warranty_policy",
        )
    ]
    search.assert_awaited_once()
    assert search.await_args.kwargs["include_general_docs"] is True


@pytest.mark.parametrize(
    ("model", "arguments"),
    [
        (SearchUserManualsInput, {}),
        (SearchUserManualsInput, {"query": "", "top_k": 1}),
        (SearchUserManualsInput, {"query": "manual", "top_k": 21}),
        (LookupErrorCodeInput, {}),
        (CheckWarrantyPolicyInput, {"product_model": "WM", "query": ""}),
    ],
)
def test_retrieval_inputs_reject_invalid_values(model, arguments):
    with pytest.raises(ValidationError):
        model.model_validate(arguments)


@pytest.mark.anyio
async def test_dispatcher_validates_and_serializes_proposal():
    output = await call_mcp_tool("propose_support_ticket", TICKET_DRAFT)

    assert output == {"action": "create_ticket", "payload": TICKET_DRAFT}
    assert json.loads(json.dumps(output)) == output
    TypeAdapter(dict).validate_python(output)


@pytest.mark.anyio
async def test_dispatcher_never_exposes_execution_tool():
    with pytest.raises(PermissionError, match="internal only"):
        await call_mcp_tool("create_support_ticket", {"confirmation_id": "x"})
    with pytest.raises(KeyError, match="Unknown MCP tool"):
        await call_mcp_tool("not_a_tool", {})


@pytest.mark.anyio
async def test_dispatcher_validates_handler_output(monkeypatch):
    async def malformed_output(params):
        return {"cause": "missing required fields"}

    spec = MCP_TOOLS_REGISTRY["lookup_error_code"]
    monkeypatch.setitem(
        MCP_TOOLS_REGISTRY, spec.name, replace(spec, handler=malformed_output)
    )
    with pytest.raises(ValidationError):
        await call_mcp_tool("lookup_error_code", {"error_code": "OE"})
