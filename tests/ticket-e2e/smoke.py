"""Verify the ticket APIs through the gateway with a disposable PostgreSQL DB."""

import asyncio
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import asyncpg

DB = "postgresql://postgres:ticket-test@postgres:5432/ticket_test"
PASSWORD = "TicketFixture!2026"


def request(method, path, expected, *, token=None, body=None, key=None, raw=False, base="http://gateway"):
    headers = {"Content-Type": "application/json", "Host": "localhost"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    req = Request(base + path, method=method, headers=headers,
                  data=json.dumps(body).encode() if body is not None else None)
    try:
        response = urlopen(req, timeout=45)
    except HTTPError as error:
        response = error
    with response:
        status, content = response.status, response.read().decode()
    assert status in expected, f"{method} {path}: expected {expected}, got {status}: {content[:500]}"
    return content if raw else json.loads(content) if content else None


def api(method, path, expected=(200,), **kwargs):
    return request(method, "/api/v1" + path, expected, **kwargs)


async def grant_admin(email):
    con = await asyncpg.connect(DB)
    try:
        assert await con.execute("UPDATE users SET role = 'admin' WHERE email = $1", email) == "UPDATE 1"
    finally:
        await con.close()


def register(label):
    email = f"{label}-{uuid.uuid4().hex}@example.test"
    auth = api("POST", "/auth/register", (201,), body={
        "email": email, "password": PASSWORD, "fullName": f"Fixture {label}",
    })
    return email, auth


def events(source):
    result = {}
    for frame in source.replace("\r\n", "\n").split("\n\n"):
        name = next((line[6:].strip() for line in frame.splitlines() if line.startswith("event:")), None)
        data = "\n".join(line[5:].lstrip() for line in frame.splitlines() if line.startswith("data:"))
        if name and data:
            result.setdefault(name, []).append(json.loads(data))
    return result


def smoke():
    assert 'id="root"' in request("GET", "/", (200,), raw=True)
    api("POST", "/internal/tickets/execute", (404,), body={"confirmation_id": str(uuid.uuid4())}, raw=True)
    _, customer = register("customer")
    _, outsider = register("outsider")
    admin_email, _ = register("admin")
    asyncio.run(grant_admin(admin_email))
    admin = api("POST", "/auth/login", (200, 201), body={"email": admin_email, "password": PASSWORD})
    u, o, a = (auth["access_token"] for auth in (customer, outsider, admin))
    internal = "/api/v1/internal/tickets/execute"
    command = {"confirmation_id": str(uuid.uuid4())}
    request("POST", internal, (401,), base="http://backend:3000", token=u, body=command)
    request("POST", internal, (401,), base="http://ai-service:8000", token=u, body=command)

    received = events(api("POST", "/chat/stream", token=u, raw=True, body={
        "message": "Máy không khởi động. Hãy chuẩn bị đề xuất tạo phiếu hỗ trợ.",
    }))
    assert "done" in received and "error" not in received and "suggested_action" in received, list(received)
    assert "mcp_tool_logs" not in received
    assert api("GET", "/tickets", token=u)["total"] == 0
    draft = received["suggested_action"][0]
    proposal_id = str(uuid.UUID(draft["proposal_id"]))
    assert draft["action"] == "create_ticket"
    conversation = received["conversation_meta"][0]["conversation_id"]
    history = api("GET", f"/conversations/{conversation}/messages", token=u)
    assert any(msg["id"] == proposal_id for msg in history)
    assert not any("mcpToolLogs" in msg or "mcp_tool_logs" in msg for msg in history)

    final = {"proposal_id": proposal_id, "subject": "Edited by customer", "description": "Unit fails to start."}
    api("POST", "/tickets/confirm", (401,), body=final)
    api("POST", "/tickets/confirm", (403, 404), token=o, body=final)
    api("POST", "/tickets/confirm", (400,), token=u, body={**final, "mcp_tool_logs": []})
    def confirm():
        return api("POST", "/tickets/confirm", (200, 201), token=u, body=final)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.submit(confirm), pool.submit(confirm)
        created, duplicate = first.result(), second.result()
    assert duplicate["id"] == created["id"]
    replay = api("POST", "/tickets/confirm", (200, 201), token=u, body={**final, "subject": "Do not overwrite"})
    assert replay["id"] == created["id"] and replay["subject"] == final["subject"]
    assert api("GET", "/tickets", token=u)["total"] == 1
    async def ticket_logs(ticket_id):
        con = await asyncpg.connect(DB)
        try:
            logs = await con.fetchval("SELECT mcp_tool_logs FROM support_tickets WHERE id = $1", uuid.UUID(ticket_id))
            return json.loads(logs)
        finally:
            await con.close()
    actual_logs = asyncio.run(ticket_logs(created["id"]))
    assert actual_logs == [{"tool": "propose_support_ticket", "status": "ok"}], actual_logs

    manual_body = {"subject": "Manual ticket", "description": "No conversation"}
    key = str(uuid.uuid4())
    manual = api("POST", "/tickets", (200, 201), token=u, body=manual_body, key=key)
    assert api("POST", "/tickets", (200, 201), token=u, body=manual_body, key=key)["id"] == manual["id"]
    detail = api("GET", f"/tickets/{manual['id']}", token=u)
    assert detail["createdByAi"] is False and detail["conversationId"] is None
    assert detail["description"] == manual_body["description"]
    private = {"mcpToolLogs", "manualIdempotencyKey", "manualPayloadHash", "issueDescription"}
    assert not private.intersection(manual) and not private.intersection(detail)

    ticket = f"/tickets/{created['id']}"
    ai_detail = api("GET", ticket, token=u)
    assert ai_detail["createdByAi"] is True and ai_detail["description"] == final["description"]
    assert not private.intersection(ai_detail)
    api("GET", ticket, (404,), token=o)
    api("GET", ticket + "/messages", (404,), token=o)
    api("PATCH", ticket + "/status", (403,), token=u, body={"status": "in_progress"})
    api("PATCH", ticket + "/status", (409,), token=a, body={"status": "closed"})
    api("PATCH", ticket + "/status", token=a, body={"status": "in_progress"})
    api("POST", ticket + "/messages", (400,), token=u, body={"content": "Invalid", "sender": "admin"})
    for token, reader, auth in [(a, u, admin), (u, a, customer)]:
        msg = api("POST", ticket + "/messages", (201,), token=token, body={"content": "A fixture reply"})
        assert msg["senderUserId"] == auth["user"]["id"]
        assert api("GET", ticket + "/messages?limit=1", token=reader)["data"][0]["id"] == msg["id"]
    api("PATCH", ticket + "/status", token=a, body={"status": "closed"})
    api("PATCH", ticket + "/status", (409,), token=a, body={"status": "in_progress"})
    for token in (u, a):
        api("POST", ticket + "/messages", (409,), token=token, body={"content": "Closed"})
        assert api("GET", ticket + "/messages", token=token)["total"] == 2
    print("Ticket smoke PASS: chat graph/SSE, confirm/MCP, replay, manual creation, ownership, thread and closure")


if __name__ == "__main__":
    smoke()
