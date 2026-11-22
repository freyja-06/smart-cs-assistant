import pytest

pytest.skip(
    "Replaced by deterministic pipeline tests in Phases 1-4",
    allow_module_level=True,
)
"""Offline contract tests for indexed retrieval and model-safe MCP tools."""

import json  # noqa: E402
from dataclasses import replace  # noqa: E402
from importlib import import_module  # noqa: E402
from unittest.mock import AsyncMock  # noqa: E402

import pytest  # noqa: E402
from app.mcp.server import (  # noqa: E402
    MCP_TOOLS_REGISTRY,
    call_mcp_tool,
    get_mcp_tool_schemas,
    list_mcp_tool_names,
)
from app.mcp.tools.check_warranty_policy import (  # noqa: E402
    CheckWarrantyPolicyInput,
    WarrantyPolicyChunk,
    check_warranty_policy,
)
from app.mcp.tools.lookup_error_code import (  # noqa: E402
    ErrorCodeLookupResult,
    LookupErrorCodeInput,
    lookup_error_code,
)
from app.mcp.tools.search_user_manuals import (  # noqa: E402
    ManualSearchResult,
    SearchUserManualsInput,
    search_user_manuals,
)
from pydantic import TypeAdapter, ValidationError  # noqa: E402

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
        "search_knowledge_sources",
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
async def test_search_user_manuals_forwards_brand_scope(monkeypatch):
    search = AsyncMock(return_value=[])
    monkeypatch.setattr(
        import_module("app.mcp.tools.search_user_manuals"),
        "execute_hybrid_rrf_search",
        search,
    )

    await search_user_manuals(
        SearchUserManualsInput(query="iAUTO-X", brand="Panasonic")
    )

    assert search.await_args.kwargs["brand"] == "Panasonic"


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
            section_title="Drainage",
            snippet=ROW["content"][:500],
        )
    ]
    search.assert_awaited_once()
    assert search.await_args.kwargs["include_general_docs"] is True


@pytest.mark.anyio
async def test_warranty_brand_alias_filters_to_philips(monkeypatch):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(return_value=[])
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    await check_warranty_policy(
        CheckWarrantyPolicyInput(query="trường hợp không được bảo hành hãng philip")
    )

    assert search.await_args.kwargs["brand"] == "Philips"


@pytest.mark.anyio
async def test_warranty_brand_normalization_handles_punctuation_and_asus(monkeypatch):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(return_value=[])
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    await check_warranty_policy(
        CheckWarrantyPolicyInput(query="ASUS, chính sách bảo hành thế nào?")
    )

    assert search.await_args.kwargs["brand"] == "ASUS"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "query",
    ["Sony, chính sách bảo hành thế nào?", "Sony: chính sách bảo hành thế nào?"],
)
async def test_unlisted_brand_scope_allows_punctuation(monkeypatch, query):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(return_value=[])
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    await check_warranty_policy(CheckWarrantyPolicyInput(query=query))

    assert search.await_args.kwargs["brand"] == "Sony"


@pytest.mark.anyio
async def test_unlisted_brand_is_kept_as_a_search_scope(monkeypatch):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(return_value=[])
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    await check_warranty_policy(
        CheckWarrantyPolicyInput(query="Sony có chính sách bảo hành thế nào?")
    )

    assert search.await_args.kwargs["brand"] == "Sony"
    assert search.await_args.kwargs["product_model"] is None


@pytest.mark.anyio
async def test_plural_brand_phrase_with_named_brand_stays_scoped(monkeypatch):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(return_value=[])
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    await check_warranty_policy(
        CheckWarrantyPolicyInput(query="các hãng LG có chính sách gì?")
    )

    assert {call.kwargs["brand"] for call in search.await_args_list} == {"LG"}


@pytest.mark.anyio
async def test_explicit_all_brands_scope_wins_over_named_brand(monkeypatch):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(return_value=[])
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    await check_warranty_policy(
        CheckWarrantyPolicyInput(query="Tất cả hãng, bao gồm LG, có chính sách gì?")
    )

    assert {call.kwargs["brand"] for call in search.await_args_list} == {None}


@pytest.mark.anyio
async def test_all_brands_warranty_query_searches_all_policies(monkeypatch):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(return_value=[])
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    assert (
        await check_warranty_policy(
            CheckWarrantyPolicyInput(
                query="Những trường hợp không được bảo hành của các thiết bị thuộc các hãng"
            )
        )
        == []
    )
    assert {call.kwargs["brand"] for call in search.await_args_list} == {None}
    assert {call.kwargs["product_model"] for call in search.await_args_list} == {None}
    assert {call.kwargs["exact_keyword"] for call in search.await_args_list} == {
        "không thuộc điều kiện bảo hành",
        "không bao gồm",
        "không áp dụng",
        "không được bảo hành",
    }
    assert all(
        call.kwargs["include_general_docs"] is True for call in search.await_args_list
    )
    assert all(call.kwargs["top_k"] == 1000 for call in search.await_args_list)


@pytest.mark.anyio
async def test_exclusion_query_drops_usage_recommendations_from_mixed_chunk(
    monkeypatch,
):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(
        return_value=[
            {
                **ROW,
                "content": (
                    "Chính sách này không áp dụng cho khách hàng mua sản phẩm đã qua "
                    "sử dụng.\n\n"
                    "Màn hình OLED nên dùng cho nội dung động, không dùng cho nội dung "
                    "tĩnh."
                ),
                "metadata": {
                    "file_name": "LG.docx",
                    "page_number": 1,
                    "doc_type": "warranty_policy",
                    "section_title": "Điều khoản bảo hành",
                },
            }
        ]
    )
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    result = await check_warranty_policy(
        CheckWarrantyPolicyInput(query="LG không được bảo hành")
    )

    assert (
        "không áp dụng cho khách hàng mua sản phẩm đã qua sử dụng" in result[0].content
    )
    assert "OLED" not in result[0].content


@pytest.mark.anyio
async def test_exclusion_query_prefers_chunks_with_exclusion_language(monkeypatch):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(
        return_value=[
            {
                **ROW,
                "content": "Điều khoản chung của chính sách LG.",
                "metadata": {
                    "file_name": "LG.docx",
                    "page_number": 1,
                    "doc_type": "warranty_policy",
                    "section_title": "Điều khoản chung",
                },
            },
            {
                **ROW,
                "content": "Sản phẩm không thuộc điều kiện bảo hành.",
                "metadata": {
                    "file_name": "LG.docx",
                    "page_number": 1,
                    "doc_type": "warranty_policy",
                    "section_title": "Ngoại lệ bảo hành",
                },
            },
        ]
    )
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    result = await check_warranty_policy(
        CheckWarrantyPolicyInput(query="LG không được bảo hành")
    )

    assert [item.content for item in result] == [
        "Sản phẩm không thuộc điều kiện bảo hành."
    ]


@pytest.mark.anyio
async def test_exclusion_query_focuses_matching_policy_text(monkeypatch):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(
        return_value=[
            {
                **ROW,
                "content": (
                    "Điều khoản chung của chính sách.\n\n"
                    "Sản phẩm không thuộc điều kiện bảo hành.\n\n"
                    "Chi tiết ngưỡng loại trừ được nêu trong tài liệu."
                ),
                "metadata": {
                    "file_name": "LG.docx",
                    "page_number": 1,
                    "doc_type": "warranty_policy",
                    "section_title": "Điều khoản bảo hành",
                },
            }
        ]
    )
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    result = await check_warranty_policy(
        CheckWarrantyPolicyInput(query="LG không được bảo hành")
    )

    assert result[0].content.startswith("Sản phẩm không thuộc điều kiện bảo hành")
    assert "Điều khoản chung" not in result[0].content


@pytest.mark.anyio
async def test_warranty_chunk_preserves_citation_context(monkeypatch):
    module = import_module("app.mcp.tools.check_warranty_policy")
    search = AsyncMock(
        return_value=[
            {
                **ROW,
                "content": "Sản phẩm không thuộc điều kiện bảo hành.",
                "metadata": {
                    "file_name": "LG.docx",
                    "page_number": 1,
                    "doc_type": "warranty_policy",
                    "section_title": "Những trường hợp không được bảo hành",
                },
            }
        ]
    )
    monkeypatch.setattr(module, "execute_hybrid_rrf_search", search)

    result = await check_warranty_policy(
        CheckWarrantyPolicyInput(query="LG không được bảo hành")
    )

    assert result[0].section_title == "Những trường hợp không được bảo hành"
    assert result[0].snippet == "Sản phẩm không thuộc điều kiện bảo hành."
    assert {call.kwargs["exact_keyword"] for call in search.await_args_list} == {
        "không thuộc điều kiện bảo hành",
        "không bao gồm",
        "không áp dụng",
        "không được bảo hành",
    }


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


def test_error_code_rejects_symptom_phrase():
    with pytest.raises(ValidationError):
        LookupErrorCodeInput(error_code="máy không hoạt động")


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
