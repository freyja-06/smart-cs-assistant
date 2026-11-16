// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, afterEach, it, expect, vi } from 'vitest';
import TicketConfirmation from './components/chat/TicketConfirmation';
import MyTickets from './pages/MyTickets';
import Chat from './pages/Chat';
import { ticketsApi } from './services/tickets';
import * as chat from './services/chat';
import * as conversations from './services/conversations';
import { useAuthStore } from './store/authStore';
import { useChatStore } from './store/chatStore';
import { api } from './lib/api';
import type { ReactNode } from 'react';
const suggestion = { action: 'create_ticket' as const, payload: { product_model: 'LG', issue_summary: 'Máy báo lỗi', error_code: 'E10', mcp_tool_logs: [{ tool: 'lookup', result: 'Found' }] } };
const ticket = { id: 'T-1', conversationId: 'c', subject: 'Máy báo lỗi', ticketCode: 'TK-20261116-001', status: 'open', createdAt: '2026-11-15T01:00:00Z' };
let root: Root; let node: HTMLDivElement; let client: QueryClient;
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  useAuthStore.setState({ token: 'qa', user: { id: 'qa', role: 'user', full_name: 'QA', email: 'qa@example.test' } });
  useChatStore.setState({ threads: {}, activeConversations: {} });
  vi.spyOn(conversations, 'getConversations').mockResolvedValue([]);
  node = document.createElement('div'); document.body.append(node); root = createRoot(node);
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
});
afterEach(async () => {
  await act(async () => root.unmount()); client.clear(); node.remove(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  useAuthStore.setState({ token: null, user: null }); useChatStore.setState({ threads: {}, activeConversations: {} }); sessionStorage.clear();
});
async function settle() { await act(async () => { await new Promise(resolve => setTimeout(resolve, 30)); }); }
async function render(child: ReactNode) { await act(async () => root.render(<QueryClientProvider client={client}><MemoryRouter>{child}</MemoryRouter></QueryClientProvider>)); await settle(); }
async function submit() { await act(async () => node.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))); await settle(); }
const card = () => <TicketConfirmation suggestion={suggestion} conversationId="c" messageId="official" disabled={false} />;
it('prefills metadata and creates only once after explicit submission, then refreshes tickets', async () => {
  let resolve!: (value: typeof ticket) => void;
  const confirm = vi.spyOn(ticketsApi, 'confirm').mockImplementation(() => new Promise(r => { resolve = r; }));
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  await render(card());
  expect(confirm).not.toHaveBeenCalled();
  expect((node.querySelector('textarea') as HTMLTextAreaElement).value).toBe('Máy báo lỗi');
  expect(node.textContent).toContain('lookup');
  await submit(); await submit();
  expect(confirm).toHaveBeenCalledTimes(1);
  expect(confirm.mock.calls[0][0]).toEqual({ conversation_id: 'c', product_model: 'LG', error_code: 'E10', subject: 'Máy báo lỗi', description: 'Máy báo lỗi', mcp_tool_logs: suggestion.payload.mcp_tool_logs });
  expect(node.textContent).toContain('Đang gửi');
  await act(async () => resolve(ticket)); await settle();
  expect(node.textContent).toContain('Đã tạo phiếu hỗ trợ #TK-20261116-001');
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ['tickets', 'qa'] });
  await render(<div />); await render(card());
  expect(node.textContent).toContain('Đã tạo phiếu hỗ trợ #TK-20261116-001');
});
it('preserves edited contents on failure and permits retry', async () => {
  const confirm = vi.spyOn(ticketsApi, 'confirm').mockRejectedValueOnce(new Error('Offline')).mockResolvedValueOnce(ticket);
  await render(card());
  await act(async () => {
    const textarea = node.querySelector('textarea')!;
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!.call(textarea, 'Nội dung đã sửa');
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await submit();
  expect(node.querySelector('[role=alert]')?.textContent).toContain('Offline');
  expect((node.querySelector('textarea') as HTMLTextAreaElement).value).toBe('Nội dung đã sửa');
  await submit();
  expect(confirm.mock.calls[1][0].description).toBe('Nội dung đã sửa');
  expect(node.textContent).toContain('#TK-20261116-001');
});
it('blocks admin and unfinished replies from creating tickets', async () => {
  const confirm = vi.spyOn(ticketsApi, 'confirm').mockResolvedValue(ticket);
  useAuthStore.setState({ user: { id: 'qa', role: 'admin', full_name: 'QA', email: 'qa@example.test' } });
  await render(card()); await submit(); expect(confirm).not.toHaveBeenCalled();
  useAuthStore.setState({ user: { id: 'qa', role: 'user', full_name: 'QA', email: 'qa@example.test' } });
  await render(<TicketConfirmation suggestion={suggestion} conversationId="c" messageId="pending" disabled />);
  await submit(); expect(confirm).not.toHaveBeenCalled();
});
it('renders ticketCode and subject from the contract', async () => {
  vi.spyOn(ticketsApi, 'getAll').mockResolvedValue({ data: [ticket], total: 1 });
  await render(<MyTickets />);
  expect(node.textContent).toContain('#TK-20261116-001'); expect(node.textContent).toContain('Máy báo lỗi'); expect(node.textContent).toContain('Mới tạo');
});
it('shows API errors instead of claiming an empty list', async () => {
  vi.spyOn(ticketsApi, 'getAll').mockRejectedValue(new Error('API unavailable'));
  await render(<MyTickets />); expect(node.querySelector('[role=alert]')?.textContent).toContain('API unavailable');
  expect(node.textContent).not.toContain('Chưa có phiếu hỗ trợ');
});
it('REST confirmation sends only documented fields and rejects invalid response', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValueOnce({ data: ticket }).mockResolvedValueOnce({ data: {} });
  const payload = { conversation_id: 'c', product_model: 'LG', subject: 'Error', description: 'Details', mcp_tool_logs: [] };
  await expect(ticketsApi.confirm(payload)).resolves.toEqual(ticket);
  expect(post).toHaveBeenCalledWith('/tickets/confirm', { ...payload, error_code: undefined });
  await expect(ticketsApi.confirm(payload)).rejects.toThrow('thiếu thông tin');
});
it('restores selected conversation after rehydration using server messages, not cached contents', async () => {
  useChatStore.getState().selectConversation('qa', 'saved', [{ id: 'old', content: 'Stale text', role: 'assistant', createdAt: '', status: 'complete' }]);
  await useChatStore.persist.rehydrate();
  const history = vi.spyOn(conversations, 'getMessages').mockResolvedValue([{ id: 'db', conversationId: 'saved', role: 'assistant', content: 'Official text', createdAt: '', status: 'complete', safety_warning: 'Server warning' }]);
  const stream = vi.spyOn(chat, 'streamChatMessage');
  await render(<Chat />);
  expect(history).toHaveBeenCalledWith('saved', expect.any(AbortSignal));
  expect(node.textContent).toContain('Official text'); expect(node.textContent).toContain('Server warning');
  expect(node.textContent).not.toContain('Stale text'); expect(stream).not.toHaveBeenCalled();
});
it('stops without completing the assistant or showing a system error', async () => {
  const stream = vi.spyOn(chat, 'streamChatMessage').mockImplementation(async (_request, options = {}) => {
    await options.onConversationMeta?.({ conversation_id: 'c', title: 'Title' });
    await options.onToken?.({ content: 'Partial' });
    return new Promise(resolve => options.signal!.addEventListener('abort', () => resolve('aborted'), { once: true }));
  });
  await render(<Chat />);
  await act(async () => (node.querySelector('.chat-prompts button') as HTMLButtonElement).click()); await settle();
  expect((node.querySelector('#chat-question') as HTMLTextAreaElement).disabled).toBe(true);
  expect((node.querySelector('[aria-label="Dừng trả lời"]') as HTMLButtonElement).disabled).toBe(false);
  await act(async () => (node.querySelector('[aria-label="Dừng trả lời"]') as HTMLButtonElement).click()); await settle();
  expect((node.querySelector('#chat-question') as HTMLTextAreaElement).disabled).toBe(false);
  expect(stream).toHaveBeenCalledTimes(1);
  expect(useChatStore.getState().threads.qa.at(-1)?.status).toBe('stopped');
  expect(node.textContent).toContain('Partial'); expect(node.querySelector('.chat-error')).toBeNull();
});
it('keeps live metadata on failure and never marks a failed reply complete', async () => {
  vi.spyOn(chat, 'streamChatMessage').mockImplementation(async (_request, options = {}) => {
    await options.onConversationMeta?.({ conversation_id: 'c', title: 'Title' });
    await options.onToken?.({ content: 'Partial reply' });
    await options.onCitation?.({ citations: [{ file_name: 'manual.pdf', page_number: 3, doc_type: 'manual' }] });
    await options.onSafetyWarning?.({ safety_warning: 'Safety first' });
    await options.onSuggestedAction?.(suggestion);
    throw new Error('Persistence failed');
  });
  await render(<Chat />);
  await act(async () => (node.querySelector('.chat-prompts button') as HTMLButtonElement).click()); await settle();
  expect(useChatStore.getState().threads.qa.at(-1)?.status).toBe('error');
  expect(node.textContent).toContain('manual.pdf'); expect(node.textContent).toContain('Safety first');
  expect(node.querySelector('.chat-error')?.textContent).toContain('Persistence failed');
  expect((node.querySelector('.chat-ticket-card button[type=submit]') as HTMLButtonElement).disabled).toBe(true);
});
it('ignores a late history response after unmount', async () => {
  useChatStore.getState().selectConversation('qa', 'old');
  let resolve!: (rows: Awaited<ReturnType<typeof conversations.getMessages>>) => void;
  vi.spyOn(conversations, 'getMessages').mockImplementation(() => new Promise(r => { resolve = r; }));
  await render(<Chat />);
  await render(<div>Different page</div>);
  useChatStore.getState().selectConversation('qa', 'new');
  await act(async () => resolve([{ id: 'late', role: 'assistant', content: 'Wrong conversation', status: 'complete', createdAt: '' }]));
  expect(useChatStore.getState().activeConversations.qa).toBe('new');
  expect(useChatStore.getState().threads.qa).toEqual([]);
});
it('does not force scrolling when the reader is looking at older messages', async () => {
  let next!: () => Promise<void>;
  let finish!: () => void;
  const gate = new Promise<void>(resolve => { finish = resolve; });
  vi.spyOn(chat, 'streamChatMessage').mockImplementation(async (_request, options = {}) => {
    next = async () => { await options.onToken?.({ content: 'More content' }); };
    await options.onToken?.({ content: 'Initial' }); await gate;
    return 'aborted';
  });
  await render(<Chat />);
  await act(async () => (node.querySelector('.chat-prompts button') as HTMLButtonElement).click()); await settle();
  const area = node.querySelector('.chat-scroll') as HTMLDivElement;
  Object.defineProperty(area, 'scrollHeight', { configurable: true, value: 2000 });
  Object.defineProperty(area, 'clientHeight', { configurable: true, value: 500 });
  await act(async () => { area.scrollTop = 100; area.dispatchEvent(new Event('scroll')); });
  await act(async () => next()); await settle();
  expect(area.scrollTop).toBe(100);
  expect(node.textContent).toContain('Tin nhắn mới nhất');
  await act(async () => finish()); await settle();
});

it('accepts list response without ticketCode and renders its subject and ID', async () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue({ data: { data: [{ id: 'uuid-only', subject: 'Contract title', status: 'open', createdAt: ticket.createdAt }], total: 1 } });
  await render(<MyTickets />);
  expect(get).toHaveBeenCalledWith('/tickets', { signal: expect.any(AbortSignal) });
  expect(node.textContent).toContain('#uuid-only');
  expect(node.textContent).toContain('Contract title');
});
it('sends the edited title and description after a failure without changing tool logs', async () => {
  const post = vi.spyOn(api, 'post').mockRejectedValueOnce(new Error('Offline')).mockResolvedValueOnce({ data: ticket });
  await render(card());
  await act(async () => {
    const title = node.querySelectorAll('input')[2];
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(title, 'Edited subject');
    title.dispatchEvent(new Event('input', { bubbles: true }));
    const description = node.querySelector('textarea')!;
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!.call(description, 'Edited details');
    description.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await submit();
  expect((node.querySelectorAll('input')[2] as HTMLInputElement).value).toBe('Edited subject');
  expect((node.querySelector('textarea') as HTMLTextAreaElement).value).toBe('Edited details');
  await submit();
  expect(post).toHaveBeenLastCalledWith('/tickets/confirm', {
    conversation_id: 'c', product_model: 'LG', error_code: 'E10', subject: 'Edited subject',
    description: 'Edited details', mcp_tool_logs: suggestion.payload.mcp_tool_logs,
  });
  expect(node.textContent).toContain('TK-20261116-001');
});
it('renders camelCase history citations after restoring and switching conversations', async () => {
  useChatStore.getState().selectConversation('qa', 'saved');
  await useChatStore.persist.rehydrate();
  vi.mocked(conversations.getConversations).mockResolvedValue([{ id: 'other', title: 'Other conversation' }]);
  vi.spyOn(api, 'get').mockImplementation(async url => ({ data: [{
    id: 'db-message', conversationId: url.includes('other') ? 'other' : 'saved', sender: 'assistant',
    content: 'Official answer', createdAt: '', safetyWarning: null, suggestedAction: null,
    citations: [{ fileName: 'Contract.pdf', pageNumber: 9, docType: 'guide', sectionTitle: 'Section name', snippet: 'Exact source' }],
  }] }));
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value: function(this: HTMLDialogElement) { this.setAttribute('open', ''); } });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', { configurable: true, value: function(this: HTMLDialogElement) { this.removeAttribute('open'); } });
  await render(<Chat />);
  expect(node.querySelector('.chat-citation-pill')?.textContent).toContain('Contract.pdf · Trang 9');
  await act(async () => (node.querySelector('.conversation-title') as HTMLButtonElement).click()); await settle();
  expect(useChatStore.getState().activeConversations.qa).toBe('other');
  expect(node.querySelector('.chat-citation-pill')?.textContent).toContain('Contract.pdf · Trang 9');
  await act(async () => (node.querySelector('.chat-citation-pill') as HTMLButtonElement).click());
  expect(node.querySelector('dialog')?.textContent).toContain('Section name');
  expect(node.querySelector('dialog')?.textContent).toContain('Exact source');
});
