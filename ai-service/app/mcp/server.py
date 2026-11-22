"""Internal ticket execution dispatcher (never exposed to LLM tool calling)."""

from typing import Any

from app.mcp.tools.execute_support_ticket import (
    TicketExecutionInput,
    execute_support_ticket,
)
from httpx import URL

MCP_EXECUTION_REGISTRY = {"create_support_ticket": execute_support_ticket}


async def call_ticket_execution_tool(
    command: TicketExecutionInput, callback_url: URL, callback_secret: str
) -> dict[str, Any]:
    """Dispatch a validated command from the authenticated internal route only."""
    return await MCP_EXECUTION_REGISTRY["create_support_ticket"](
        command, callback_url, callback_secret
    )
