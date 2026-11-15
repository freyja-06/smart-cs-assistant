// @vitest-environment jsdom
import { beforeEach, afterEach, it, expect, vi } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import ChatSidebar from './components/chat/ChatSidebar';
import * as service from './services/conversations';
import * as chatService from './services/chat';
import { api } from './lib/api';
import { useChatStore } from './store/chatStore';
beforeEach(() => { vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true); });
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });
it('uses REST history only and restores metadata oldest first', async () => {
  const spy = vi.spyOn(api, 'get').mockResolvedValue({ data: [
    { id: '1', conversationId: 'abc', sender: 'user', content: 'Question', createdAt: '2026-11-12T10:00:00Z', citations: [], safetyWarning: null, suggestedAction: null },
    { id: '2', conversationId: 'abc', sender: 'assistant', content: 'Answer', createdAt: '2026-11-12T10:01:00Z', citations: [{ file_name: 'manual.pdf', page_number: 2, doc_type: 'manual' }], safetyWarning: 'Warning', suggestedAction: { action: 'create_ticket', payload: { product_model: 'LG', issue_description: 'Error' } } },
  ] });  const messages = await service.getMessages('abc');
  expect(spy).toHaveBeenCalledWith('/conversations/abc/messages', { signal: undefined });
  expect(messages.map(row => row.id)).toEqual(['1', '2']);
  expect(messages[1].safety_warning).toBe('Warning');
  expect(messages[1].citations?.[0].file_name).toBe('manual.pdf');
  expect(messages[1].suggested_action?.action).toBe('create_ticket');
});
it('uses PATCH and DELETE with encoded IDs', async () => {
  const patch = vi.spyOn(api, 'patch').mockResolvedValue({});
  const remove = vi.spyOn(api, 'delete').mockResolvedValue({});
  await service.renameConversation('a/b', 'New title'); await service.deleteConversation('a/b');
  expect(patch).toHaveBeenCalledWith('/conversations/a%2Fb', { title: 'New title' });
  expect(remove).toHaveBeenCalledWith('/conversations/a%2Fb');
});
it('parses fragmented SSE without losing meta, unicode tokens or completion', async () => {
  const raw = 'event: conversation_meta\r\ndata: {"conversation_id":"abc","title":"Máy giặt"}\r\n\r\nevent: token\ndata: {"content":"Xin chào"}\n\nevent: done\ndata: {}\n\n';
  const bytes = new TextEncoder().encode(raw);
  const body = new ReadableStream<Uint8Array>({ start(controller) { for (let i = 0; i < bytes.length; i += 3) controller.enqueue(bytes.slice(i, i + 3)); controller.close(); } });
  const events = [];
  for await (const event of service.readEvents(body, new AbortController().signal)) events.push(event);
  expect(events.map(event => event.event)).toEqual(['conversation_meta', 'token', 'done']);
  expect(events[1].data.content).toBe('Xin chào');
});
it('sends only the new message and nullable conversation ID to backend', async () => {
  const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, body: new ReadableStream({ start(controller) { controller.enqueue(new TextEncoder().encode('event: done\ndata: {"status":"completed"}\n\n')); controller.close(); } }) });
  vi.stubGlobal('fetch', fetcher);
  for await (const event of service.streamConversation('Hello', null, new AbortController().signal)) void event;
  const request = fetcher.mock.calls[0][1];
  expect(JSON.parse(request.body)).toEqual({ message: 'Hello', conversation_id: null });
});
it('assigns server conversation ID without resetting the running reply', () => {
  useChatStore.getState().selectConversation('qa', null);
  const id = useChatStore.getState().startTurn('qa', 'Hello');
  useChatStore.getState().appendToken('qa', id, 'First ');
  useChatStore.getState().setConversationId('qa', 'server-id');
  useChatStore.getState().appendToken('qa', id, 'second');
  expect(useChatStore.getState().activeConversations.qa).toBe('server-id');
  expect(useChatStore.getState().threads.qa.at(-1)?.content).toBe('First second');
  useChatStore.getState().selectConversation('qa', null);
  expect(useChatStore.getState().threads.qa).toEqual([]);
});
it('renders backend order, selected row, and locks switching while streaming', async () => {
  vi.spyOn(service, 'getConversations').mockResolvedValue([{ id: 'b', title: 'Newest' }, { id: 'a', title: 'Older' }]);
  const select = vi.fn();
  useChatStore.getState().setConversationId('qa', 'b');
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const node = document.createElement('div'); document.body.append(node); const root = createRoot(node);
  try {
    await act(async () => root.render(<QueryClientProvider client={client}><ChatSidebar owner="qa" busy={true} onSelect={select} /></QueryClientProvider>));
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 30)); });
    const buttons = [...node.querySelectorAll<HTMLButtonElement>('.conversation-title')];
    expect(buttons.map(button => button.textContent)).toEqual(['Newest', 'Older']);
    expect(buttons[0].getAttribute('aria-current')).toBe('page');
    expect(buttons.every(button => button.disabled)).toBe(true);
    buttons[1].click(); expect(select).not.toHaveBeenCalled();
  } finally { await act(async () => root.unmount()); node.remove(); client.clear(); }
});
it('keeps failed deletion, supports retry and clears the selected conversation only on success', async () => {
  vi.spyOn(service, 'getConversations').mockResolvedValue([{ id: 'b', title: 'Keep me' }]);
  const remove = vi.spyOn(service, 'deleteConversation').mockRejectedValueOnce(new Error('Offline')).mockResolvedValueOnce();
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value: function(this: HTMLDialogElement) { this.setAttribute('open', ''); } });
  const select = vi.fn(); useChatStore.getState().setConversationId('qa', 'b');
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const node = document.createElement('div'); document.body.append(node); const root = createRoot(node);
  const settle = async () => { await act(async () => { await new Promise(resolve => setTimeout(resolve, 30)); }); };
  try {
    await act(async () => root.render(<QueryClientProvider client={client}><ChatSidebar owner="qa" busy={false} onSelect={select} /></QueryClientProvider>));
    await settle();
    await act(async () => (node.querySelectorAll('.conversation-actions button')[1] as HTMLButtonElement).click());
    expect(remove).not.toHaveBeenCalled();
    expect(node.querySelector('dialog')?.textContent).toContain('không thể hoàn tác');
    await act(async () => node.querySelector('dialog form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
    await settle();
    expect(select).not.toHaveBeenCalled();
    expect(node.querySelector('.conversation-title')?.textContent).toBe('Keep me');
    expect(node.querySelector('dialog [role=alert]')).not.toBeNull();
    await act(async () => node.querySelector('dialog form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
    await settle();
    expect(remove).toHaveBeenCalledTimes(2);
    expect(select).toHaveBeenCalledWith(null);
    expect(node.querySelector('.conversation-toast')?.textContent).toContain('Đã xóa');
  } finally { await act(async () => root.unmount()); node.remove(); client.clear(); }
});
it('Chat keeps one stream alive after conversation_meta and restores history without AI calls', async () => {
  const { default: Chat } = await import('./pages/Chat');
  const { useAuthStore } = await import('./store/authStore');
  useAuthStore.setState({ user: { id: 'chat-qa', email: 'qa@example.test', full_name: 'QA', role: 'user' }, token: 'qa' });
  useChatStore.getState().selectConversation('chat-qa', null);
  vi.spyOn(service, 'getConversations').mockResolvedValue([{ id: 'old', title: 'Saved history' }]);
  const history = vi.spyOn(service, 'getMessages').mockImplementation(async id => id === 'new-id'
    ? [{ id: 'official', conversationId: id, content: 'First second', role: 'assistant', createdAt: '', status: 'complete' }]
    : [{ id: 'saved', conversationId: id, content: 'Saved answer', role: 'assistant', createdAt: '', status: 'complete', safety_warning: 'Saved warning' }]);
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const stream = vi.spyOn(chatService, 'streamChatMessage').mockImplementation(async (_request, options = {}) => {
    await options.onConversationMeta?.({ conversation_id: 'new-id', title: 'Server title' });
    await options.onToken?.({ content: 'First ' });
    await options.onSafetyWarning?.({ safety_warning: 'Live warning' });
    await gate;
    await options.onToken?.({ content: 'second' });
    await options.onDone?.({ status: 'completed' });
    return 'completed';
  });  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const node = document.createElement('div'); document.body.append(node); const root = createRoot(node);
  const settle = async () => { await act(async () => { await new Promise(resolve => setTimeout(resolve, 30)); }); };
  try {
    await act(async () => root.render(<QueryClientProvider client={client}><Chat /></QueryClientProvider>)); await settle();
    await act(async () => (node.querySelector('.chat-prompts button') as HTMLButtonElement).click()); await settle();
    expect(useChatStore.getState().activeConversations['chat-qa']).toBe('new-id');
    expect(node.textContent).toContain('Server title');
    expect(node.textContent).toContain('Live warning');
    expect(node.querySelector('.message-bubble')?.textContent).toBeTruthy();
    expect([...node.querySelectorAll<HTMLButtonElement>('.conversation-title')].every(button => button.disabled)).toBe(true);
    await act(async () => release()); await settle();
    expect(stream).toHaveBeenCalledTimes(1);
    expect(node.textContent).toContain('First second');
    await act(async () => (node.querySelector('.conversation-title') as HTMLButtonElement).click()); await settle();
    expect(history).toHaveBeenCalledWith('old', expect.any(AbortSignal));
    expect(node.textContent).toContain('Saved answer');
    expect(node.textContent).toContain('Saved warning');
    expect(stream).toHaveBeenCalledTimes(1);
  } finally { release(); await act(async () => root.unmount()); node.remove(); client.clear(); useAuthStore.setState({ user: null, token: null }); }
});
