# Multi-conversation Chat Portal

Frontend uses one active conversation ID in chatStore, shared by Chat and ChatSidebar.
New conversation clears only the displayed messages. It does not delete stored conversations.
While streaming, selecting/creating/renaming/deleting conversations is disabled.
History is fetched separately; no AI request is made to load history.

## API contract awaiting TV2 integration
- GET /api/v1/conversations: array (or data array), backend order retained.
- GET /api/v1/conversations/:id/messages: array (or data array), sorted oldest first.
- PATCH /api/v1/conversations/:id: { title }.
- DELETE /api/v1/conversations/:id.
- POST /api/v1/chat/stream: { conversation_id: string | null, message }.
- SSE: conversation_meta { conversation_id, title }, token { content },
  citation { citations }, safety_warning { safety_warning }, suggested_action,
  done; error { message }.

History accepts createdAt/created_at, safetyWarning/safety_warning,
suggestedAction/suggested_action. Citation metadata is preserved.
The current backend checkout does not implement ConversationsModule or the chat
stream controller. Real API and multi-turn AI context need verification with TV2/TV1.
VITE_MOCK_CHAT=true in development uses per-user in-memory demo conversations.
Demo data resets on full page reload; real history is stored by the backend.

## Verification
npm.cmd run lint
npm.cmd run build
npm.cmd test

Test coverage includes request paths/payload, fragmented SSE, metadata restoration,
single active ID, stream continuity after conversation_meta, switching locks,
confirmation and failed/successful deletion. Tests use mocked requests and do not
delete real conversations.
