from asyncio import timeout
from typing import Any
from uuid import UUID

from httpx import URL, AsyncClient, HTTPError, TimeoutException
from pydantic import BaseModel, ConfigDict

CALLBACK_PATH = "/api/v1/internal/tickets/execute"
CALLBACK_TIMEOUT_SECONDS = 5.0


class TicketExecutionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    confirmation_id: UUID


class TicketCallbackError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__("Ticket callback failed")
        self.status_code = status_code


async def execute_support_ticket(
    params: TicketExecutionInput, callback_url: URL, callback_secret: str
) -> dict[str, Any]:
    try:
        async with timeout(CALLBACK_TIMEOUT_SECONDS):
            async with AsyncClient(
                timeout=CALLBACK_TIMEOUT_SECONDS, trust_env=False
            ) as client:
                response = await client.post(
                    callback_url,
                    json=params.model_dump(mode="json"),
                    headers={"Authorization": f"Bearer {callback_secret}"},
                )
        if response.status_code in (404, 409, 422):
            raise TicketCallbackError(response.status_code)
        response.raise_for_status()
        ticket = response.json()
        if not isinstance(ticket, dict) or not ticket:
            raise TicketCallbackError(502)
        return ticket
    except (TimeoutException, TimeoutError):
        raise TicketCallbackError(504) from None
    except (HTTPError, ValueError):
        raise TicketCallbackError(502) from None
