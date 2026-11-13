# Multi-conversation Chat and service contract

## REST DTOs verified against the backend checkout (2026-11-13)
Transport is implemented in src/services/chat.ts using the shared Axios client.
services/conversations.ts is a compatibility adapter for the current Sidebar/Chat.

- GET /api/v1/conversations -> Conversation[]; backend order retained.
- POST /api/v1/conversations -> Conversation; body {} or { title }.
- GET /api/v1/conversations/:id/messages -> ChatMessage[] in backend chronological order.
- PATCH /api/v1/conversations/:id -> Conversation; body { title }.
- DELETE /api/v1/conversations/:id -> 204.

Conversation fields: id, userId, title, status, productId, createdAt, updatedAt.
Message fields: id, conversationId, sender, content, citations, safetyWarning,
suggestedAction, createdAt. These camelCase names match the actual NestJS DTOs.
No user_id or history is submitted by the frontend.
ChatViewMessage is a separate local UI type; toChatViewMessage adapts sender and metadata.
ChatMessageMetadata groups the snake_case fields used by SSE/UI, not a fictitious REST field.

## SSE transport
POST /api/v1/chat/stream sends { conversation_id: string | null, message } with JWT.
The backend checkout currently has REST ConversationsModule but no chat stream
controller. SSE follows the task contract and requires TV1/TV2 integration testing.

Events:
- conversation_meta { conversation_id, title }
- token { content }
- citation { citations: [...] }
- safety_warning { safety_warning }
- suggested_action { action: "create_ticket", payload: { product_model, issue_description, error_code?, steps_already_tried? } }
- done { status: "completed" } -- backend persistence succeeded
- error { message }

streamChatMessage(request, options) returns completed, aborted, or error.
Options accept signal and/or abortController, plus onConversationMeta, onToken,
onCitation, onSafetyWarning, onSuggestedAction, onDone, onError.
Callbacks may be asynchronous and are dispatched in stream order.
Errors invoke onError once; without onError they reject the returned promise.
User cancellation returns aborted without onError or onDone.
EOF without valid done is a protocol error, never success.
The existing generator-based Chat uses the same validated transport, not another parser.

The parser supports split UTF-8, multiple frames/chunk, fragmented frames,
LF/CRLF/CR, comments and multiline data. Incomplete final frames are discarded
per SSE framing rules; missing done is then reported by the transport.
Readers are cancelled/released on completion, error, abort or early exit.
REST and stream calls use the real backend. Existing mock reply helpers are
retained only for isolated demo/fixture tests; they do not replace real transport.

## UI
One active conversation ID in chatStore is shared by Chat and ChatSidebar.
New conversation clears displayed messages only. Switching is disabled while
streaming; loading history never calls AI.

## Verification
npm.cmd run lint
npm.cmd run build
npm.cmd test

Tests mock HTTP/SSE; they do not delete real conversations or prove backend
persistence. Confirm real SSE payloads and multi-turn context with TV1/TV2.
