"""In-process MCP tool registry. The execution registry is never offered to the model."""

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from app.mcp.tools import (
    CheckWarrantyPolicyInput,
    ErrorCodeLookupResult,
    LookupErrorCodeInput,
    ManualSearchResult,
    SearchUserManualsInput,
    SearchKnowledgeSourcesInput,
    KnowledgeSourceSearchResult,
    search_knowledge_sources,
    WarrantyPolicyChunk,
    check_warranty_policy,
    lookup_error_code,
    search_user_manuals,
)
from app.mcp.tools.execute_support_ticket import (
    TicketExecutionInput,
    execute_support_ticket,
)
from app.schemas.ticket_metadata import propose_support_ticket, ticket_draft_parameters
from httpx import URL
from pydantic import BaseModel, TypeAdapter


@dataclass(frozen=True)
class MCPToolSpec:
    name: str
    description: str
    input_model: type[BaseModel] | None
    output_type: Any
    handler: Callable[[Any], Awaitable[Any]]

    def input_schema(self) -> dict[str, Any]:
        if self.input_model is None:
            return ticket_draft_parameters()
        return self.input_model.model_json_schema()


async def _propose_support_ticket(arguments: dict[str, Any]) -> dict[str, Any]:
    return propose_support_ticket(arguments)


MCP_TOOLS_REGISTRY: dict[str, MCPToolSpec] = {
    "search_knowledge_sources": MCPToolSpec(
        name="search_knowledge_sources",
        description="Tìm các nguồn tài liệu bằng metadata catalog; không trả về nội dung hoặc bằng chứng.",
        input_model=SearchKnowledgeSourcesInput,
        output_type=KnowledgeSourceSearchResult,
        handler=search_knowledge_sources,
    ),
    "search_user_manuals": MCPToolSpec(
        name="search_user_manuals",
        description="Tìm hướng dẫn sử dụng và cảnh báo an toàn trong tài liệu đã lập chỉ mục.",
        input_model=SearchUserManualsInput,
        output_type=list[ManualSearchResult],
        handler=search_user_manuals,
    ),
    "lookup_error_code": MCPToolSpec(
        name="lookup_error_code",
        description="Chỉ tra cứu khi khách cung cấp mã lỗi cụ thể như OE, IE, dE hoặc UE; không dùng cho mô tả triệu chứng chung.",
        input_model=LookupErrorCodeInput,
        output_type=ErrorCodeLookupResult | None,
        handler=lookup_error_code,
    ),
    "check_warranty_policy": MCPToolSpec(
        name="check_warranty_policy",
        description="Tra cứu điều kiện và thời hạn bảo hành trong tài liệu đã lập chỉ mục.",
        input_model=CheckWarrantyPolicyInput,
        output_type=list[WarrantyPolicyChunk],
        handler=check_warranty_policy,
    ),
    "propose_support_ticket": MCPToolSpec(
        name="propose_support_ticket",
        description="Soạn nháp phiếu hỗ trợ để khách hàng xem lại và xác nhận. Không tạo phiếu.",
        input_model=None,
        output_type=dict[str, Any],
        handler=_propose_support_ticket,
    ),
}

MCP_EXECUTION_REGISTRY = {"create_support_ticket": execute_support_ticket}


def list_mcp_tool_names() -> list[str]:
    return list(MCP_TOOLS_REGISTRY)


def get_mcp_tool_schemas() -> list[dict[str, Any]]:
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "input_schema": spec.input_schema(),
            "output_schema": TypeAdapter(spec.output_type).json_schema(),
        }
        for spec in MCP_TOOLS_REGISTRY.values()
    ]


async def call_mcp_tool(tool_name: str, arguments: dict[str, Any]) -> Any:
    if tool_name in MCP_EXECUTION_REGISTRY:
        raise PermissionError("Ticket execution is internal only")
    if tool_name not in MCP_TOOLS_REGISTRY:
        raise KeyError("Unknown MCP tool")

    spec = MCP_TOOLS_REGISTRY[tool_name]
    validated_input = (
        spec.input_model.model_validate(arguments) if spec.input_model else arguments
    )
    result = await spec.handler(validated_input)
    output_adapter = TypeAdapter(spec.output_type)
    return output_adapter.dump_python(
        output_adapter.validate_python(result), mode="json"
    )


async def call_ticket_execution_tool(
    command: TicketExecutionInput, callback_url: URL, callback_secret: str
) -> dict[str, Any]:
    """Dispatch a validated command from the authenticated internal route only."""
    return await MCP_EXECUTION_REGISTRY["create_support_ticket"](
        command, callback_url, callback_secret
    )
