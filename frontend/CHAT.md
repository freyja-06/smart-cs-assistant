# Mock AI chat
Route: /chat. Available after sign-in. The sidebar and home banner link to it.

## Scope
Chat demo is enabled in development with VITE_MOCK_CHAT=true (or explicit legacy VITE_MOCK_AUTH=true). Real authentication does not require mock authentication.
Auth remains separate from the reply simulator: no AI or backend request is made.
Production/non-mock mode displays a connection notice and disables send.
Replies are deterministic Vietnamese scenario text, not real diagnosis, citations or warranty advice.
Supported examples: greetings, error codes, warranty, user manuals, technician requests.
A model identifier mentioned earlier in the conversation can be echoed in later replies.

## Controls
- Enter submits; Shift+Enter adds a newline. IME composition does not submit.
- Empty/whitespace input is rejected. Maximum input is 2,000 characters.
- One reply at a time; users can draft the next question while a reply streams.
- Stop aborts the active timer/stream. Partial text stays visible and is marked stopped.
- Navigation/logout aborts the active stream.
- New conversation asks for confirmation before clearing this account's current demo thread.
- History persists in sessionStorage, keyed by user id, with at most 100 messages per account.
- Reloaded partial replies become stopped. Different accounts do not share their displayed thread.
- Closing the tab clears this temporary history. No server-side conversation history is implemented.
- Message text is rendered as plain text (including angle brackets); no raw HTML rendering.

## Follow-up integration
Replace src/services/chat.ts with an authenticated backend stream adapter after the API contract is confirmed.
The current stream is a local async generator, NOT a real SSE implementation.
Future integration must handle token, citation, suggested_action, done and error events, JWT/401, cancellation and fragmented SSE frames.
Source citation modals, safety boxes, ticket confirmation and a saved-conversation list remain separate future tasks.

## Checks
npm run test; npm run build; npm run lint.
Browser checks: login redirect to /chat; prompt/send; multiple turns; blank input; stop; reload; new conversation; desktop/mobile overflow.

## Admin chat
Admin opens /admin/chat from AdminLayout; customer continues to use /chat. Both use the same mock streaming, stop, new-conversation and tab history features. History is isolated by account user.id. Guests return to login; customer access to /admin/chat redirects to /chat. Backend AI integration remains pending, as for customer chat.
