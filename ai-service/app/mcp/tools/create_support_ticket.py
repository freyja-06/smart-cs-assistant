"""Ticket stub only: no database writes and no backend API calls.

The Agent must suggest create_ticket, never execute it autonomously. Direct
handler calls are for trusted code/tests after UI confirmation; dispatch via
call_mcp_tool enforces the trusted caller's confirmation signal.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CreateSupportTicketInput(BaseModel):
    conversation_id: str = Field(
        ..., min_length=1, description="ID của phiên hội thoại hiện tại"
    )
    product_model: str = Field(..., min_length=1, description="Mã model gặp sự cố")
    error_code: str | None = Field(default=None, description="Mã lỗi thiết bị (nếu có)")
    issue_description: str = Field(
        ..., min_length=1, description="Tóm tắt hiện tượng lỗi của thiết bị"
    )
    steps_already_tried: str = Field(
        ...,
        min_length=1,
        description="Các bước khách xác nhận đã thử nhưng không hết lỗi",
    )


class CreateTicketResult(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    ticket_id: str = Field(..., description="Mã định danh phiếu hỗ trợ")
    status: Literal["open"] = Field(default="open", description="Trạng thái khởi tạo")


async def create_support_ticket(params: CreateSupportTicketInput) -> CreateTicketResult:
    """Return a deterministic demo ID; does not create a real support ticket."""
    return CreateTicketResult(
        ticket_id=f"ticket-stub-{params.conversation_id[:8]}", status="open"
    )
