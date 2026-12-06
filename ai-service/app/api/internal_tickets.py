from hmac import compare_digest
from typing import Any

from app.config import Settings, get_settings
from app.core.service_auth import matches_bearer, valid_service_secret
from app.mcp.server import call_ticket_execution_tool
from app.mcp.tools.execute_support_ticket import (
    CALLBACK_PATH,
    TicketCallbackError,
    TicketExecutionInput,
)
from fastapi import APIRouter, Depends, HTTPException, Request
from httpx import URL, InvalidURL

router = APIRouter(include_in_schema=False)


def _callback_config(settings: Settings) -> tuple[URL, str, str]:
    dispatch = settings.ticket_dispatch_secret.get_secret_value()
    callback = settings.ticket_callback_secret.get_secret_value()
    if (
        not valid_service_secret(dispatch)
        or not valid_service_secret(callback)
        or compare_digest(dispatch, callback)
    ):
        raise HTTPException(503, "Ticket execution is unavailable")

    try:
        base = URL(settings.backend_internal_url.rstrip("/"))
        if (
            base.scheme not in {"http", "https"}
            or not base.host
            or base.userinfo
            or base.query
            or base.fragment
        ):
            raise InvalidURL("Invalid backend base URL")
        url = base.copy_with(path=base.path.rstrip("/") + CALLBACK_PATH)
    except (InvalidURL, ValueError):
        raise HTTPException(503, "Ticket execution is unavailable") from None
    return url, dispatch, callback


@router.post(CALLBACK_PATH)
async def execute_ticket(
    request: Request, settings: Settings = Depends(get_settings)
) -> dict[str, Any]:
    callback_url, dispatch, callback = _callback_config(settings)
    if not matches_bearer(request.headers.get("Authorization", ""), dispatch):
        raise HTTPException(
            401, "Unauthorized ticket dispatch", headers={"WWW-Authenticate": "Bearer"}
        )

    try:
        command = TicketExecutionInput.model_validate(await request.json())
    except ValueError:
        raise HTTPException(422, "Invalid ticket execution command") from None

    try:
        return await call_ticket_execution_tool(command, callback_url, callback)
    except TicketCallbackError as exc:
        raise HTTPException(
            exc.status_code, "Ticket execution did not complete"
        ) from None
