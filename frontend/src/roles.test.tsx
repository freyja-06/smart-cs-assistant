// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import { AppRoutes } from './App';
import { useAuthStore } from './store/authStore';
import { postLoginDestination } from './lib/permissions';
import { validateLogin, validateRegistration } from './lib/authValidation';
import { restoreUser } from './types/auth';
import type { Role } from './types/auth';
vi.mock('./pages/Chat', () => ({ default: () => <main>Chat thử nghiệm</main> }));
vi.mock('./pages/ProductList', () => ({ default: () => <main><h1>Quản lý sản phẩm</h1></main> }));
let container: HTMLDivElement;
let root: Root;
let client: QueryClient;
function LocationProbe() {
  const location = useLocation();
  return <output data-path={location.pathname} data-from={location.state?.from} />;
}
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  localStorage.clear();
  useAuthStore.getState().logout();
  container = document.createElement('div'); document.body.append(container);
  root = createRoot(container);
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
});
afterEach(async () => {
  await act(async () => root.unmount());
  client.clear(); container.remove(); vi.unstubAllGlobals();
});
function signIn(role: Role) {
  useAuthStore.getState().setSession({ access_token: 'test-token', token_type: 'bearer', user: { id: role, full_name: 'Demo', email: role + '@example.com', role } });
}
async function renderPath(path: string) {
  await act(async () => root.render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><AppRoutes /><LocationProbe /></MemoryRouter></QueryClientProvider>));
}
const currentPath = () => container.querySelector('output')?.getAttribute('data-path');
it.each(['/admin/chat', '/chat', '/my-tickets', '/admin/products', '/admin/documents', '/admin/tickets'])('requires login for %s', async path => {
  await renderPath(path);
  expect(currentPath()).toBe('/login');
  expect(container.querySelector('output')?.getAttribute('data-from')).toBe(path);
  expect(container.querySelector('[aria-label="Đăng xuất"]')).toBeNull();
});
it.each(['/admin/chat', '/admin', '/admin/products', '/admin/documents', '/admin/tickets', '/admin/unknown'])('redirects user away from %s', async path => {
  signIn('user'); await renderPath(path);
  expect(currentPath()).toBe('/chat');
  expect(container.querySelector('[aria-label="Điều hướng quản trị"]')).toBeNull();
  expect(container.querySelector('[aria-label="Điều hướng khách hàng"]')).not.toBeNull();
});
it.each([['/admin/products', 'Quản lý sản phẩm'], ['/admin/documents', 'Kho tài liệu'], ['/admin/tickets', 'Quản lý phiếu hỗ trợ']])('renders admin layout at %s', async (path, heading) => {
  signIn('admin'); await renderPath(path);
  expect(currentPath()).toBe(path);
  expect(container.querySelector('h1')?.textContent).toContain(heading);
  expect(container.querySelector('[aria-label="Điều hướng quản trị"]')).not.toBeNull();
  expect(container.querySelector('[aria-label="Điều hướng khách hàng"]')).toBeNull();
});
it('renders customer tickets and removes protected content on logout', async () => {
  signIn('user'); await renderPath('/my-tickets');
  expect(container.querySelector('h1')?.textContent).toBe('Phiếu hỗ trợ của tôi');
  await act(async () => (container.querySelector('[aria-label="Đăng xuất"]') as HTMLButtonElement).click());
  expect(currentPath()).toBe('/login');
  expect(useAuthStore.getState().token).toBeNull();
  expect(container.querySelector('[aria-label="Điều hướng khách hàng"]')).toBeNull();
});
it.each(['/chat', '/my-tickets', '/login', '/'])('routes admin to admin home from %s', async path => {
  signIn('admin'); await renderPath(path);
  expect(currentPath()).toBe('/admin/products');
});
it('shows login validation errors in the form without submitting', async () => {
  await renderPath('/login');
  await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(container.querySelectorAll('[role="alert"]').length).toBe(2);
  expect(container.querySelectorAll('[aria-invalid="true"]').length).toBe(2);
  expect(useAuthStore.getState().token).toBeNull();
});
it('shows all registration errors in the form', async () => {
  await renderPath('/register');
  await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(container.querySelectorAll('[role="alert"]').length).toBe(4);
});
it('restricts return destinations to the authenticated role and local origin', () => {
  expect(postLoginDestination('user', '/my-tickets?q=1#latest')).toBe('/my-tickets?q=1#latest');
  expect(postLoginDestination('admin', '/admin/documents')).toBe('/admin/documents');
  for (const destination of ['/admin/products', '//evil.test', 'https://evil.test', '/chat/../admin/tickets', '/unknown', null])
    expect(postLoginDestination('user', destination)).toBe('/chat');
  expect(postLoginDestination('admin', '/chat')).toBe('/admin/products');
});
it('validates credentials and restricts legacy migration to mock users', () => {
  expect(validateLogin({ email: 'bad', password: '' })).toHaveProperty('email');
  const input = { full_name: 'Demo', email: 'demo@example.com', password: 'Password123!' };
  expect(validateRegistration(input, input.password)).toEqual({});
  expect(validateRegistration(input, 'different')).toHaveProperty('confirmation');
  expect(validateRegistration({ ...input, password: 'short' }, 'short')).toHaveProperty('password');
  const legacy = { id: '1', email: input.email, full_name: 'Demo', role: 'agent' };
  expect(restoreUser(legacy)).toBeNull();
  expect(restoreUser(legacy, true)?.role).toBe('user');
  expect(restoreUser({ ...legacy, role: 'owner' }, true)).toBeNull();
});

it.each(['/admin/chat', '/admin/chat/'])('renders admin chat with its own navigation and chat sizing at %s', async path => {
  signIn('admin'); await renderPath(path);
  expect(currentPath()).toBe(path);
  expect(container.textContent).toContain('Chat thử nghiệm');
  expect(container.querySelector('.workspace-chat')).not.toBeNull();
  expect(container.querySelector('[aria-label="Điều hướng quản trị"] a[href="/admin/chat"]')).not.toBeNull();
  expect(container.querySelector('[aria-label="Điều hướng khách hàng"]')).toBeNull();
});
it('opens chat from the admin menu and logs out from chat', async () => {
  signIn('admin'); await renderPath('/admin/products');
  await act(async () => (container.querySelector('a[href="/admin/chat"]') as HTMLAnchorElement).click());
  expect(currentPath()).toBe('/admin/chat');
  await act(async () => (container.querySelector('[aria-label="Đăng xuất"]') as HTMLButtonElement).click());
  expect(currentPath()).toBe('/login');
  expect(container.textContent).not.toContain('Chat thử nghiệm');
});
it('preserves the admin chat return destination only for admin', () => {
  expect(postLoginDestination('admin', '/admin/chat')).toBe('/admin/chat');
  expect(postLoginDestination('user', '/admin/chat')).toBe('/chat');
});
it('clears inconsistent auth state when token exists without a valid user', async () => {
  useAuthStore.setState({ token: 'orphan-jwt', user: null });
  await renderPath('/login');
  expect(useAuthStore.getState().token).toBeNull();
  expect(useAuthStore.getState().user).toBeNull();
  expect(currentPath()).toBe('/login');
});
