"""Internal MCP registry API; importing does not start any server."""

from app.mcp.server import (
    MCP_TOOLS_REGISTRY,
    MCPToolSpec,
    call_mcp_tool,
    get_mcp_tool_schemas,
    list_mcp_tool_names,
)

__all__ = [
    "MCPToolSpec",
    "MCP_TOOLS_REGISTRY",
    "list_mcp_tool_names",
    "get_mcp_tool_schemas",
    "call_mcp_tool",
]
