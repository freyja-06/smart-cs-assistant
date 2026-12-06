// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { readEvents, streamChatMessage, createConversation, getConversations, getMessages, renameConversation } from './services/chat';
import { api } from './lib/api';
import { useAuthStore } from './store/authStore';
const encoder = new TextEncoder();
function body(text: string, width = 4096) {
  const bytes = encoder.encode(text);
  return new ReadableStream<Uint8Array>({ start(controller) {
    for (let index = 0; index < bytes.length; index += width) controller.enqueue(bytes.slice(index, index + width));
    controller.close();
  } });
}
function response(text: string, width?: number) {
  const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, body: body(text, width) });
  vi.stubGlobal('fetch', fetcher); return fetcher;
}
const done = 'event: done\ndata: {"status":"completed"}\n\n';
const input = { conversation_id: null, message: 'Xin chào' };
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); useAuthStore.setState({ token: null, user: null }); });
describe('SSE framing', () => {
  it.each([1, 2, 3, 7, 4096])('handles UTF-8 and multiple events at chunk width %i', async width => {
    const frames = [];
    for await (const event of readEvents(body(': heartbeat\r\nevent: token\r\ndata: {"content":"Chào bạn 👋"}\r\n\r\n' + done, width), new AbortController().signal)) frames.push(event);
    expect(frames).toEqual([{ event: 'token', data: { content: 'Chào bạn 👋' } }, { event: 'done', data: { status: 'completed' } }]);
  });
  it('handles CR-only, multiline data, ignored fields and repeated event fields', async () => {
    const frames = [];
    for await (const event of readEvents(body('id: 12\rretry: 1000\revent: unused\revent: token\rdata: {\rdata: "content": "hello"}\r\r', 1), new AbortController().signal)) frames.push(event);
    expect(frames).toEqual([{ event: 'token', data: { content: 'hello' } }]);
  });
  it('discards incomplete frames at EOF', async () => {
    const frames = [];
    for await (const event of readEvents(body('event: token\ndata: {"content":"partial"}'), new AbortController().signal)) frames.push(event);
    expect(frames).toEqual([]);
  });
});
it('dispatches all callbacks in order and recognizes persisted done', async () => {
  const action = { action: 'create_ticket', proposal_id: '11111111-1111-4111-8111-111111111111', payload: { product_model: 'LG', subject: 'Error', description: 'Details' } };
  const events = [
    ['conversation_meta', { conversation_id: 'id', title: 'Title' }],
    ['token', { content: 'Hello' }],
    ['citation', { citations: [{ file_name: 'a.pdf', page_number: 1, doc_type: 'manual' }] }],
    ['safety_warning', { safety_warning: 'Warning' }],
    ['suggested_action', action],
    ['done', { status: 'completed' }],
  ] as const;
  response(events.map(([event, data]) => 'event: ' + event + '\ndata: ' + JSON.stringify(data) + '\n\n').join(''), 2);
  const order: string[] = [];
  const onError = vi.fn();
  const result = await streamChatMessage(input, {
    onConversationMeta: data => { expect(data.conversation_id).toBe('id'); order.push('meta'); },
    onToken: () => { order.push('token'); },
    onCitation: () => { order.push('citation'); },
    onSafetyWarning: () => { order.push('safety'); },
    onSuggestedAction: data => { expect(data).toEqual(action); order.push('action'); },
    onDone: data => { expect(data.status).toBe('completed'); order.push('done'); },
    onError,
  });
  expect(result).toBe('completed'); expect(onError).not.toHaveBeenCalled();
  expect(order).toEqual(['meta', 'token', 'citation', 'safety', 'action', 'done']);
});
it.each([
  'event: token\ndata: broken\n\n',
  'event: token\ndata: {"content":12}\n\n',
  'event: done\ndata: {"status":"failed"}\n\n',
  'event: error\ndata: {"message":"Persistence failed"}\n\n',
  'event: token\ndata: {"content":"unfinished"}\n\n',
  '',
])('reports protocol/server/EOF errors once without onDone: %s', async text => {
  response(text);
  const onError = vi.fn(); const onDone = vi.fn();
  expect(await streamChatMessage(input, { onError, onDone })).toBe('error');
  expect(onError).toHaveBeenCalledTimes(1); expect(onDone).not.toHaveBeenCalled();
});
it('keeps tokens and completion when optional metadata is malformed or an event is unknown', async () => {
  response('event: future_metadata\ndata: invalid json\n\n' +
    'event: citation\ndata: []\n\n' +
    'event: safety_warning\ndata: {"safety_warning":42}\n\n' +
    'event: suggested_action\ndata: {"action":"create_ticket","proposal_id":"invalid","payload":{"issue_summary":"not legacy"}}\n\n' +
    'event: token\ndata: {"content":"still streaming"}\n\n' + done);
  const onToken = vi.fn(); const onDone = vi.fn(); const onSuggestedAction = vi.fn(); const onError = vi.fn();
  expect(await streamChatMessage(input, { onToken, onDone, onSuggestedAction, onError })).toBe('completed');
  expect(onToken).toHaveBeenCalledWith({ content: 'still streaming' });
  expect(onDone).toHaveBeenCalledTimes(1);
  expect(onSuggestedAction).not.toHaveBeenCalled();
  expect(onError).not.toHaveBeenCalled();
});
it('ignores unknown events without inferring completion', async () => {
  response('event: heartbeat\ndata: {}\n\n' + done);
  const onDone = vi.fn();
  expect(await streamChatMessage(input, { onDone })).toBe('completed');
  expect(onDone).toHaveBeenCalledTimes(1);
});
it('sends JWT and exact request payload without user or history', async () => {
  useAuthStore.setState({ token: 'jwt-test' });
  const fetcher = response(done);
  await streamChatMessage(input);
  const options = fetcher.mock.calls[0][1];
  expect(options.headers.Authorization).toBe('Bearer jwt-test');
  expect(JSON.parse(options.body)).toEqual(input);
  expect(options.signal).toBeInstanceOf(AbortSignal);
});
it('does not fetch for a pre-aborted signal', async () => {
  const fetcher = response(done);
  const controller = new AbortController(); controller.abort();
  const onError = vi.fn();
  expect(await streamChatMessage(input, { signal: controller.signal, onError })).toBe('aborted');
  expect(fetcher).not.toHaveBeenCalled(); expect(onError).not.toHaveBeenCalled();
});
it('aborts mid-frame processing without delivering later callbacks', async () => {
  response('event: token\ndata: {"content":"first"}\n\n' + 'event: token\ndata: {"content":"second"}\n\n' + done);
  const abortController = new AbortController(); const onDone = vi.fn(); const onError = vi.fn();
  const onToken = vi.fn(() => abortController.abort());
  expect(await streamChatMessage(input, { abortController, onToken, onDone, onError })).toBe('aborted');
  expect(onToken).toHaveBeenCalledTimes(1); expect(onDone).not.toHaveBeenCalled(); expect(onError).not.toHaveBeenCalled();
});
it('cancels a pending reader and releases its lock on abort', async () => {
  const cancel = vi.fn(); const stream = new ReadableStream<Uint8Array>({ cancel });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, body: stream }));
  const controller = new AbortController(); const onError = vi.fn();
  const task = streamChatMessage(input, { signal: controller.signal, onError });
  await new Promise(resolve => setTimeout(resolve, 0)); controller.abort();
  expect(await task).toBe('aborted'); expect(cancel).toHaveBeenCalledTimes(1);
  expect(stream.locked).toBe(false); expect(onError).not.toHaveBeenCalled();
});
it.each([400, 401, 403, 429, 500])('reports HTTP %i and does not parse body', async status => {
  const cancel = vi.fn();
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status, body: { cancel: async () => cancel() } }));
  const onError = vi.fn();
  expect(await streamChatMessage(input, { onError })).toBe('error');
  expect(onError.mock.calls[0][0].status).toBe(status); expect(cancel).toHaveBeenCalled();
});
it('rejects missing body and network failures when no error callback is supplied', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, body: null }));
  await expect(streamChatMessage(input)).rejects.toThrow('stream');
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Network failed')));
  await expect(streamChatMessage(input)).rejects.toThrow('Network failed');
});
it('preserves real REST DTO field names and server ordering; creates without ownership fields', async () => {
  const conversation = { id: 'id', userId: 'owner', title: 'Title', status: 'active', productId: null, createdAt: 'date', updatedAt: 'date' };
  const get = vi.spyOn(api, 'get').mockResolvedValueOnce({ data: [conversation] }).mockResolvedValueOnce({ data: [{ sender: 'assistant', conversationId: 'id' }] });
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: conversation });
  const patch = vi.spyOn(api, 'patch').mockResolvedValue({ data: conversation });
  expect(await getConversations()).toEqual([conversation]);
  expect(await getMessages('id')).toEqual([{ sender: 'assistant', conversationId: 'id' }]);
  expect(await createConversation()).toEqual(conversation); expect(post).toHaveBeenLastCalledWith('/conversations', {});
  await createConversation('Title'); expect(post).toHaveBeenLastCalledWith('/conversations', { title: 'Title' });
  expect(await renameConversation('id', 'Title')).toEqual(conversation);
  expect(patch).toHaveBeenCalledWith('/conversations/id', { title: 'Title' });
  expect(get).toHaveBeenCalledTimes(2);
});
it('does not log out a newer session when an old stream returns 401', async () => {
  useAuthStore.setState({ token: 'old-token' });
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => {
    useAuthStore.setState({ token: 'new-token' });
    return { ok: false, status: 401, body: null };
  }));
  await streamChatMessage(input, { onError: vi.fn() });
  expect(useAuthStore.getState().token).toBe('new-token');
});
it('logs out the matching session on 401', async () => {
  useAuthStore.setState({ token: 'expired-token' });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 401, body: null }));
  await streamChatMessage(input, { onError: vi.fn() });
  expect(useAuthStore.getState().token).toBeNull();
});
it('reports reader failure and releases the stream lock', async () => {
  const stream = new ReadableStream<Uint8Array>({ start(controller) { controller.error(new Error('Disconnected')); } });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, body: stream }));
  const onError = vi.fn();
  expect(await streamChatMessage(input, { onError })).toBe('error');
  expect(onError).toHaveBeenCalledTimes(1);
  expect(stream.locked).toBe(false);
});

it.each([null, undefined, {}, 'invalid'])('safely renders history when citations is %s', async citations => {
  const { toChatViewMessage } = await import('./services/chat');
  const message = { id: 'm', conversationId: 'c', sender: 'user', content: 'Hello', createdAt: '', citations, safetyWarning: null, suggestedAction: null };
  // Deliberately exercise malformed runtime input despite the declared REST DTO.
  const view = toChatViewMessage(message as unknown as import('./types/chat').ChatMessage);
  expect(view.citations).toEqual([]);
  expect(view.content).toBe('Hello');
});
it('accepts nullable optional metadata in SSE and history without losing valid citations', async () => {
  const { toChatViewMessage } = await import('./services/chat');
  const citation = { file_name: 'manual.pdf', page_number: 1, doc_type: 'manual', section_title: null, snippet: null };
  const action = { action: 'create_ticket', payload: { product_model: 'LG', issue_description: 'Error', error_code: null, steps_already_tried: null, mcp_tool_logs: ['private'] } };
  const readOnly = { action: 'create_ticket', payload: { product_model: 'LG', subject: 'Error', description: 'Error' } };
  response('event: citation\ndata: ' + JSON.stringify({ citations: [citation] }) + '\n\nevent: suggested_action\ndata: ' + JSON.stringify(action) + '\n\n' + done);
  const onCitation = vi.fn(); const onSuggestedAction = vi.fn(); const onError = vi.fn();
  expect(await streamChatMessage(input, { onCitation, onSuggestedAction, onError })).toBe('completed');
  expect(onError).not.toHaveBeenCalled();
  expect(onCitation).toHaveBeenCalledWith({ citations: [citation] });
  expect(onSuggestedAction).toHaveBeenCalledWith(readOnly);
  const view = toChatViewMessage({ id: 'm', conversationId: 'c', sender: 'assistant', content: '', createdAt: '', citations: [citation, {}], safetyWarning: null, suggestedAction: action });
  expect(view.citations).toEqual([citation]);
  expect(view.suggested_action).toEqual(readOnly);
});
it('still rejects wrong optional field types instead of accepting malformed metadata', async () => {
  const { isCitation, normalizeSuggestedAction } = await import('./services/chat');
  expect(isCitation({ file_name: 'a.pdf', page_number: 1, doc_type: 'manual', snippet: 42 })).toBe(false);
  expect(normalizeSuggestedAction({ action: 'create_ticket', payload: { product_model: 'LG', issue_description: 'Error', error_code: {} } })).toBeNull();
});

it('normalizes camelCase REST citations and preserves snake_case history citations', async () => {
  const { toChatViewMessage } = await import('./services/chat');
  const base = { id: 'm', conversationId: 'c', sender: 'assistant' as const, content: 'Answer', createdAt: '', safetyWarning: null, suggestedAction: null };
  const camel = { fileName: 'Manual.pdf', pageNumber: 14, docType: 'manual', sectionTitle: 'Troubleshooting', snippet: 'Original text' };
  const snake = { file_name: 'Warranty.pdf', page_number: 2, doc_type: 'warranty_policy', section_title: null, snippet: null };
  const view = toChatViewMessage({ ...base, citations: [camel, snake, null as unknown as Record<string, unknown>] });
  expect(view.citations).toEqual([
    { file_name: 'Manual.pdf', page_number: 14, doc_type: 'manual', section_title: 'Troubleshooting', snippet: 'Original text' },
    snake,
  ]);
});
