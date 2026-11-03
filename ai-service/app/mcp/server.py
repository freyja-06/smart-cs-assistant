"""In-process MCP tool registry and schema export, not a network MCP server.

Week 2 handlers only return synthetic data. Do not expose them as grounded
retrieval tools to customers or bind the ticket handler to an autonomous Agent.
"""

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from app.mcp.tools import (
    CheckWarrantyPolicyInput,
    CreateSupportTicketInput,
    CreateTicketResult,
    ErrorCodeLookupResult,
    LookupErrorCodeInput,
    ManualSearchResult,
    SearchUserManualsInput,
    WarrantyPolicyChunk,
    check_warranty_policy,
    create_support_ticket,
    lookup_error_code,
    search_user_manuals,
)
from pydantic import BaseModel, TypeAdapter


@dataclass(frozen=True)
class MCPToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    output_type: Any
    handler: Callable[[Any], Awaitable[Any]]
    requires_user_confirmation: bool = False


MCP_TOOLS_REGISTRY: dict[str, MCPToolSpec] = {
    "search_user_manuals": MCPToolSpec(
        name="search_user_manuals",
        description=(
            "[Week 2 STUB] Tìm kiếm ngữ nghĩa trong hướng dẫn sử dụng, "
            "quy trình vận hành, cảnh báo an toàn theo model sản phẩm."
        ),
        input_model=SearchUserManualsInput,
        output_type=list[ManualSearchResult],
        handler=search_user_manuals,
    ),
    "lookup_error_code": MCPToolSpec(
        name="lookup_error_code",
        description=(
            "[Week 2 STUB] Tra cứu nguyên nhân và các bước tự xử lý cho một mã lỗi "
            "cụ thể (Hybrid Search từ khóa mã lỗi và ngữ nghĩa triệu chứng)."
        ),
        input_model=LookupErrorCodeInput,
        output_type=ErrorCodeLookupResult,
        handler=lookup_error_code,
    ),
    "check_warranty_policy": MCPToolSpec(
        name="check_warranty_policy",
        description=(
            "[Week 2 STUB] Tra cứu chính sách đổi trả, điều kiện và thời hạn bảo hành."
        ),
        input_model=CheckWarrantyPolicyInput,
        output_type=list[WarrantyPolicyChunk],
        handler=check_warranty_policy,
    ),
    "create_support_ticket": MCPToolSpec(
        name="create_support_ticket",
        description=(
            "[Week 2 STUB] Khởi tạo phiếu kỹ thuật khi khách đã thử các bước mà vẫn lỗi. "
            "CHỈ gọi sau khi khách hàng (role 'user') đã bấm xác nhận trên UI. "
            "Agent chỉ gợi ý suggested_action: create_ticket, không tự gọi tool này."
        ),
        input_model=CreateSupportTicketInput,
        output_type=CreateTicketResult,
        handler=create_support_ticket,
        requires_user_confirmation=True,
    ),
}


def list_mcp_tool_names() -> list[str]:
    """Return the four tools in contract order."""
    return list(MCP_TOOLS_REGISTRY)


def get_mcp_tool_schemas() -> list[dict[str, Any]]:
    """Export Pydantic JSON Schemas for documentation and future adapters.

    These internal snake_case descriptors need an adapter for MCP wire format.
    The complete documentation list is not an autonomous Agent allowlist.
    """
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "requires_user_confirmation": spec.requires_user_confirmation,
            "input_schema": spec.input_model.model_json_schema(),
            "output_schema": TypeAdapter(spec.output_type).json_schema(),
        }
        for spec in MCP_TOOLS_REGISTRY.values()
    ]


async def call_mcp_tool(
    tool_name: str,
    arguments: dict[str, Any],
    *,
    user_confirmed: bool = False,
) -> Any:
    """Validate input/output and return JSON-compatible data.

    user_confirmed is a trusted caller signal, NEVER an LLM-supplied argument.
    A future Backend integration must authenticate the user and verify their
    UI confirmation before setting it; this helper is not an auth boundary.
    """
    if tool_name not in MCP_TOOLS_REGISTRY:
        raise KeyError(f"Unknown MCP tool: '{tool_name}'")

    spec = MCP_TOOLS_REGISTRY[tool_name]
    if spec.requires_user_confirmation and user_confirmed is not True:
        raise PermissionError(f"MCP tool '{tool_name}' requires user confirmation")

    validated_input = spec.input_model.model_validate(arguments)
    result = await spec.handler(validated_input)
    output_adapter = TypeAdapter(spec.output_type)
    validated_output = output_adapter.validate_python(result)
    return output_adapter.dump_python(validated_output, mode="json")
