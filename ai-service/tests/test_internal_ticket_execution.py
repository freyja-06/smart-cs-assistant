import json

import httpx
import pytest
from app.config import Settings, get_settings
from app.main import app
from app.mcp.server import call_mcp_tool

CONFIRMATION_ID = "d42c33ca-3444-44d2-904b-67438868a425"
DISPATCH = "synthetic-dispatch"
CALLBACK = "synthetic-callback"
PATH = "/api/v1/internal/tickets/execute"
TICKET = {
    "id": "0ccd397e-701e-4732-97c1-159925b80f90",
    "ticketCode": "TK-20261119-001",
    "status": "open",
    "subject": "Device error",
}


@pytest.fixture
def configure(monkeypatch):
    def configure_backend(handler, **overrides):
        from app.mcp.tools import execute_support_ticket

        async_client = httpx.AsyncClient

        def backend_client(**kwargs):
            assert kwargs["timeout"] == 5.0
            assert kwargs["trust_env"] is False
            assert not kwargs.get("follow_redirects", False)
            return async_client(transport=httpx.MockTransport(handler), **kwargs)

        settings = Settings(
            **{
                "backend_internal_url": "http://backend:3000/",
                "ticket_dispatch_secret": DISPATCH,
                "ticket_callback_secret": CALLBACK,
                **overrides,
            }
        )
        monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
        monkeypatch.setattr(execute_support_ticket, "AsyncClient", backend_client)

    return configure_backend


@pytest.mark.anyio
async def test_dispatch_calls_real_registry_callback(client, configure):
    def callback(request):
        assert request.method == "POST"
        assert str(request.url) == f"http://backend:3000{PATH}"
        assert request.headers["Authorization"] == f"Bearer {CALLBACK}"
        assert json.loads(request.content) == {"confirmation_id": CONFIRMATION_ID}
        return httpx.Response(201, json=TICKET)

    configure(callback)
    response = await client.post(
        PATH,
        json={"confirmation_id": CONFIRMATION_ID},
        headers={"Authorization": f"Bearer {DISPATCH}"},
    )
    assert response.status_code == 200
    assert response.json() == TICKET


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("headers", "body", "overrides", "status"),
    [
        ({}, {"confirmation_id": CONFIRMATION_ID}, {}, 401),
        (
            {"Authorization": f"Bearer {CALLBACK}"},
            {"confirmation_id": CONFIRMATION_ID},
            {},
            401,
        ),
        (
            {"Authorization": f"Bearer {DISPATCH}"},
            {"confirmation_id": "private-text"},
            {},
            422,
        ),
        (
            {"Authorization": f"Bearer {DISPATCH}"},
            {"confirmation_id": CONFIRMATION_ID, "user_confirmed": True},
            {},
            422,
        ),
        (
            {"Authorization": f"Bearer {DISPATCH}"},
            {"confirmation_id": CONFIRMATION_ID},
            {"ticket_dispatch_secret": ""},
            503,
        ),
        (
            {"Authorization": f"Bearer {DISPATCH}"},
            {"confirmation_id": CONFIRMATION_ID},
            {"ticket_callback_secret": ""},
            503,
        ),
        (
            {"Authorization": f"Bearer {DISPATCH}"},
            {"confirmation_id": CONFIRMATION_ID},
            {"ticket_callback_secret": DISPATCH},
            503,
        ),
    ],
)
async def test_dispatch_rejects_bad_auth_body_or_config(
    client, configure, headers, body, overrides, status
):
    def callback(request):
        pytest.fail("Invalid dispatch reached backend callback")

    configure(callback, **overrides)
    response = await client.post(PATH, json=body, headers=headers)
    assert response.status_code == status
    assert not any(
        secret in response.text for secret in (DISPATCH, CALLBACK, "private-text")
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "upstream_status, status",
    [(409, 409), (500, 502), (307, 502), (200, 502), (None, 504)],
)
async def test_callback_failures_do_not_expose_details(
    client, configure, upstream_status, status
):
    def callback(request):
        if upstream_status is None:
            raise httpx.ReadTimeout("private-text")
        return httpx.Response(upstream_status, text="private-text")

    configure(callback)
    response = await client.post(
        PATH,
        json={"confirmation_id": CONFIRMATION_ID},
        headers={"Authorization": f"Bearer {DISPATCH}"},
    )
    assert response.status_code == status
    assert "private-text" not in response.text


@pytest.mark.anyio
async def test_llm_dispatch_cannot_execute_using_boolean_confirmation():
    with pytest.raises(PermissionError):
        await call_mcp_tool(
            "create_support_ticket", {"confirmation_id": CONFIRMATION_ID}
        )
    with pytest.raises(TypeError):
        await call_mcp_tool(
            "create_support_ticket",
            {"confirmation_id": CONFIRMATION_ID},
            user_confirmed=True,
        )
