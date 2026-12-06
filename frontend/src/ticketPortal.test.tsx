// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { QueryClient, QueryClientProvider, focusManager } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { AppRoutes } from './App';
import { api } from './lib/api';
import { useAuthStore } from './store/authStore';
import type { Role } from './types/auth';

const own = { id: '11111111-1111-4111-8111-111111111111', userId: 'u1', title: 'Hội thoại của tôi' };
const ticket = { id: 't', ticketCode: 'TK-1', subject: 'Thiết bị hỏng', description: 'Mô tả yêu cầu', userId: 'u1', productModel: null, errorCode: null, createdByAi: false, status: 'open', createdAt: '2026-11-19T08:00:00.000Z', updatedAt: '2026-11-19T08:00:00.000Z' };
let root: Root; let node: HTMLDivElement; let client: QueryClient;
function signIn(role: Role, id = 'u1') { useAuthStore.setState({ user: { id, email: `${id}@test.dev`, full_name: id, role }, token: id }); }
const flush = () => act(async () => { await new Promise(resolve => setTimeout(resolve, 25)); });
async function render(path: string, role: Role = 'user') {
  signIn(role);
  await act(async () => root.render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter></QueryClientProvider>));
  await flush();
}
function findButton(text: string) { return [...node.querySelectorAll('button')].find(button => button.textContent?.trim() === text); }
async function click(text: string) { const target = findButton(text); expect(target).toBeDefined(); await act(async () => target!.click()); await flush(); }
function setInput(selector: string, value: string) {
  const input = node.querySelector<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>(selector)!;
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), 'value')!.set!.call(input, value);
  input.dispatchEvent(new Event(input.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
}
async function submit(times = 1) {
  const form = node.querySelector('.tickets-page form');
  expect(form).not.toBeNull();
  await act(async () => { for (let i = 0; i < times; i++) form!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });
  await flush();
}
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  node = document.createElement('div'); document.body.append(node); root = createRoot(node);
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
});
afterEach(async () => {
  await act(async () => root.unmount()); client.clear(); node.remove(); focusManager.setFocused(undefined);
  vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); useAuthStore.setState({ user: null, token: null });
});

it('keeps a manual draft and UUID on retry, only offering own conversations and preventing duplicate submits', async () => {
  vi.spyOn(api, 'get').mockImplementation(async url => ({ data: url === '/conversations' ? [own, { ...own, id: 'foreign', userId: 'u2', title: 'Không được thấy' }] : { data: [], total: 0 } }));
  const post = vi.spyOn(api, 'post').mockRejectedValueOnce(new Error('Mất kết nối')).mockResolvedValue({ data: ticket });
  await render('/my-tickets/new');
  expect(node.textContent).toContain(own.title); expect(node.textContent).not.toContain('Không được thấy');
  await act(async () => {
    setInput('[name="subject"]', ' Thiết bị hỏng '); setInput('[name="description"]', 'Mô tả yêu cầu');
    setInput('[name="steps_already_tried"]', 'Khởi động lại'); setInput('[name="conversation_id"]', own.id);
  });
  await submit(2);
  expect(post).toHaveBeenCalledTimes(1);
  expect(node.textContent).toContain('Mất kết nối'); expect((node.querySelector('[name="subject"]') as HTMLInputElement).value).toBe(' Thiết bị hỏng ');
  const first = post.mock.calls[0];
  expect(first[0]).toBe('/tickets'); expect(first[1]).toEqual({ subject: 'Thiết bị hỏng', description: 'Mô tả yêu cầu', steps_already_tried: 'Khởi động lại', conversation_id: own.id });
  expect(first[2]?.headers?.['Idempotency-Key']).toMatch(/^[0-9a-f-]{36}$/i);
  await submit(); expect(post.mock.calls[1]).toEqual(first);
});

it('filters and paginates both list views, and avoids displaying cached data from a previous identity', async () => {
  const get = vi.spyOn(api, 'get').mockImplementation(async () => ({ data: { data: [ticket], total: 45 } }));
  await render('/admin/tickets', 'admin');
  expect(node.querySelector('a[href="/admin/tickets/t"]')).not.toBeNull();
  await act(async () => setInput('[name="status"]', 'open')); await flush();
  await click('Trang sau');
  expect(get).toHaveBeenLastCalledWith('/tickets', { params: { status: 'open', page: 2, limit: 20 }, signal: expect.any(AbortSignal) });
  get.mockImplementation(() => new Promise(() => {}));
  await act(async () => signIn('admin', 'u2')); await flush();
  expect(node.textContent).not.toContain(ticket.subject);
});

it('renders chronological messages, retains failed replies, and lets the customer advance to older pages but not patch status', async () => {
  const makeMessage = (id: string, content: string) => ({ id, sender: 'user', senderUserId: 'u1', content, createdAt: '2026-11-19' });
  const get = vi.spyOn(api, 'get').mockImplementation(async (url, config) => ({ data: url.endsWith('/messages') ? {
    data: (config?.params as { page?: number } | undefined)?.page === 2 ? [makeMessage('0', 'Tin cũ hơn')] : [makeMessage('2', 'Tin mới'), makeMessage('1', 'Tin đầu')], total: 21,
  } : ticket }));
  const post = vi.spyOn(api, 'post').mockRejectedValueOnce(new Error('Gửi lỗi')).mockResolvedValue({ data: makeMessage('3', 'Nội dung') });
  await render('/my-tickets/t');
  expect(node.textContent).toContain(ticket.description);
  expect(node.textContent!.indexOf('Tin đầu')).toBeLessThan(node.textContent!.indexOf('Tin mới'));
  expect(findButton('Chuyển sang Đang xử lý')).toBeUndefined();
  await click('Tin cũ hơn');
  expect(get).toHaveBeenLastCalledWith('/tickets/t/messages', { params: { page: 2, limit: 20 }, signal: expect.any(AbortSignal) });
  await act(async () => setInput('textarea', ' Nội dung '));
  await submit(2);
  expect(post).toHaveBeenCalledTimes(1); expect(node.textContent).toContain('Gửi lỗi');
  expect(node.querySelector('textarea')?.value).toBe(' Nội dung ');
  await submit();
  expect(post).toHaveBeenLastCalledWith('/tickets/t/messages', { content: 'Nội dung' });
  expect(node.querySelector('textarea')?.value).toBe('');
});

it('lets admin advance only to the next status and makes a closed ticket read-only', async () => {
  let status = 'open';
  vi.spyOn(api, 'get').mockImplementation(async url => ({ data: url.endsWith('/messages') ? { data: [], total: 0 } : { ...ticket, status } }));
  const patch = vi.spyOn(api, 'patch').mockImplementation(async (_url, input) => { status = (input as { status: string }).status; return { data: { ...ticket, status } }; });
  await render('/admin/tickets/t', 'admin');
  expect(findButton('Chuyển sang Đã đóng')).toBeUndefined();
  await click('Chuyển sang Đang xử lý');
  expect(patch).toHaveBeenLastCalledWith('/tickets/t/status', { status: 'in_progress' });
  await click('Chuyển sang Đã đóng');
  expect(patch).toHaveBeenLastCalledWith('/tickets/t/status', { status: 'closed' });
  expect(node.querySelector('textarea')).toBeNull();
  expect(node.textContent).toContain('chỉ được xem');
});

it('polls only the mounted list every 15 seconds, skips a hidden tab and refreshes on focus', async () => {
  vi.useFakeTimers(); focusManager.setFocused(true);
  const get = vi.spyOn(api, 'get').mockImplementation(async url => ({ data: url === '/tickets' ? { data: [ticket], total: 1 } : [] }));
  const count = () => get.mock.calls.filter(([url]) => url === '/tickets').length;
  signIn('user');
  await act(async () => root.render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/my-tickets']}><AppRoutes /></MemoryRouter></QueryClientProvider>));
  const tick = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
  await tick(20); expect(count()).toBe(1);
  await tick(15_000); expect(count()).toBe(2);
  await act(async () => focusManager.setFocused(false));
  await tick(30_000); expect(count()).toBe(2);
  await act(async () => focusManager.setFocused(true));
  await tick(5); expect(count()).toBe(3);
  await act(async () => node.querySelector<HTMLAnchorElement>('a[href="/my-tickets/new"]')!.click());
  await tick(30_000); expect(count()).toBe(3);
});
