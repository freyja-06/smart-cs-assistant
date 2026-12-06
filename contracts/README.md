# Ticket metadata v1

[`ticket-metadata.v1.schema.json`](ticket-metadata.v1.schema.json) is the shared JSON Schema (draft 2020-12). Validate the event-specific `$defs` against the same file, with UUID format validation enabled. Do not maintain a second wire schema in a service.

[`fixtures/ticket-metadata.v1.json`](fixtures/ticket-metadata.v1.json) contains shared `{name, definition, valid, value}` cases. AI and backend tests should resolve each `definition` against the canonical schema and assert that validation of `value` matches `valid`. The frontend can run the same fixtures against its parser for the public event definitions.

| SSE event | AI → backend | Backend → browser |
| --- | --- | --- |
| `citation` | `citationEvent`: `{citations: [...]}` | Same shape |
| `safety_warning` | `safetyWarningEvent`: `{safety_warning: "..."}` | Same shape |
| `suggested_action` | `upstreamDraft`: `{action: "create_ticket", payload: {subject, description, ...}}` | `publicAction`: same draft plus top-level `proposal_id` |
| `mcp_tool_logs` | `mcpToolLogsEvent`: `{logs: [{tool, status}]}`, up to 20 entries | Never forward |

The backend validates the upstream draft and derives `proposal_id` from the saved assistant message UUID before exposing the proposal. The AI never generates that UUID. Neither the proposal nor the logs authorize execution.

## Internal AI integration

- The backend calls `POST /api/v1/chat/stream` with `Authorization: Bearer <TICKET_DISPATCH_SECRET>` to receive proposals and tool logs. Without matching authorization, and on the unversioned `/chat/stream`, those events are omitted. Keep the AI service off public ingress. Both routes emit validated metadata before `done`. AI waits until the provider completes a round before releasing that round's text, so tool-round prose is never emitted and time to first token includes that wait.
- The existing AI image uses `/app` as its working directory. Its build context is `ai-service/`, so the repository-level schema is not copied by the Dockerfile. Mount the repository `contracts/` directory read-only at `/contracts` or package it there from a repository-root build context. Without the schema, the agent cannot initialize its model tools.
- After user confirmation, the backend dispatches `POST /api/v1/internal/tickets/execute` to the AI with exactly `{ "confirmation_id": "<UUID>" }` and `Authorization: Bearer <TICKET_DISPATCH_SECRET>`. The privileged MCP registry calls `${BACKEND_INTERNAL_URL}/api/v1/internal/tickets/execute` with the same body and `Authorization: Bearer <TICKET_CALLBACK_SECRET>`; it never forwards user credentials. Configure both nonempty, distinct secrets on the services, and keep this route off public ingress.
- A successful callback returns the backend ticket object. Callback `404`, `409`, and `422` are propagated without their raw body; a timeout returns `504`, and other callback failures return `502`. Invalid AI configuration returns `503`, bad dispatch authentication `401`, and an invalid command `422`. The AI does not retry; the backend owns confirmation state, authorization, persistence, and idempotency.
