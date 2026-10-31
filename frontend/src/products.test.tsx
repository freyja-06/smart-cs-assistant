// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { AxiosError, AxiosHeaders } from 'axios';
import ProductList from './pages/ProductList';
import { productsApi } from './services/products';
import { api } from './lib/api';
import { useAuthStore } from './store/authStore';
import { login, register, normalizeAuthResponse } from './services/auth';
import { validateProduct } from './types/product';
import type { Product } from './types/product';

let root: Root;
let container: HTMLDivElement;
let client: QueryClient;
const product: Product = { id: 'one', name: 'Máy giặt', modelCode: 'WM/01', category: 'washing_machine', manufacturer: null, description: null, createdAt: '', updatedAt: '' };
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  vi.stubEnv('VITE_MOCK_AUTH', 'false');
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value: function(this: HTMLDialogElement) { this.setAttribute('open', ''); } });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', { configurable: true, value: function(this: HTMLDialogElement) { this.removeAttribute('open'); } });
  useAuthStore.getState().setSession({ access_token: 'real-test', token_type: 'bearer', user: { id: 'admin', full_name: 'Admin', email: 'admin@example.com', role: 'admin' } });
  container = document.createElement('div'); document.body.append(container);
  root = createRoot(container);
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
});
afterEach(async () => {
  await act(async () => root.unmount());
  container.remove(); client.clear(); useAuthStore.getState().logout();
  vi.restoreAllMocks(); vi.unstubAllEnvs(); vi.unstubAllGlobals();
});
async function render() {
  await act(async () => root.render(<QueryClientProvider client={client}><ProductList /></QueryClientProvider>));
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 30)); });
}
async function click(selector: string) {
  await act(async () => (container.querySelector(selector) as HTMLButtonElement).click());
}
async function submit() {
  await act(async () => container.querySelector('dialog form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 30)); });
}
async function fill(selector: string, value: string) {
  await act(async () => {
    const element = container.querySelector(selector)! as HTMLInputElement;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(element, value);
    element.dispatchEvent(new Event('input', { bubbles: true }));
  });
}
it('adapts real login response and sends camelCase registration without privileged fields', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { access_token: 'jwt', user: { id: 'u', email: 'u@example.com', fullName: 'User', role: 'user' } } });
  expect((await login({ email: ' U@example.com ', password: 'Password123!' })).user.full_name).toBe('User');
  await register({ full_name: ' User ', email: ' U@example.com ', password: 'Password123!' });
  expect(post).toHaveBeenLastCalledWith('/auth/register', { fullName: 'User', email: 'u@example.com', password: 'Password123!' });
  expect(() => normalizeAuthResponse({ access_token: 'jwt', user: { id: 'u', email: 'u@example.com', fullName: 'User', role: 'owner' } })).toThrow();
});
it('handles bad credentials without pretending login succeeded', async () => {
  vi.spyOn(api, 'post').mockRejectedValue(new AxiosError('Unauthorized', '', undefined, undefined, { status: 401, statusText: '', data: {}, headers: new AxiosHeaders(), config: { headers: new AxiosHeaders() } }));
  await expect(login({ email: 'u@example.com', password: 'wrong' })).rejects.toThrow('Email hoặc mật khẩu');
});
it('filters by category and prevents customer write controls', async () => {
  vi.spyOn(productsApi, 'getAll').mockResolvedValue({ total: 2, data: [product, { ...product, id: 'two', modelCode: 'NET', category: 'network_device', name: 'Router' }] });
  await render();
  await act(async () => {
    const select = container.querySelector('select')!;
    select.value = 'network_device'; select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  expect(container.querySelector('tbody')!.textContent).toContain('Router');
  expect(container.querySelector('tbody')!.textContent).not.toContain('Máy giặt');
  await act(async () => useAuthStore.getState().setSession({ access_token: 'user', token_type: 'bearer', user: { id: 'u', email: 'u@e.com', full_name: 'User', role: 'user' } }));
  expect(container.querySelector('.product-actions')).toBeNull();
  expect(container.textContent).not.toContain('Thêm sản phẩm');
});
it('validates create, trims payload, saves and invalidates products', async () => {
  const get = vi.spyOn(productsApi, 'getAll').mockResolvedValue({ total: 1, data: [product] });
  const create = vi.spyOn(productsApi, 'create').mockResolvedValue(product);
  await render(); await click('.page-heading button'); await submit();
  expect(create).not.toHaveBeenCalled();
  expect(container.querySelectorAll('[role="alert"]').length).toBeGreaterThan(0);
  await fill('#product-modelCode', ' NEW/01 '); await fill('#product-name', ' Sản phẩm mới ');
  await submit();
  expect(create).toHaveBeenCalledWith({ modelCode: 'NEW/01', name: 'Sản phẩm mới', category: 'washing_machine', manufacturer: '', description: '' });
  expect(container.querySelector('dialog')).toBeNull();
  expect(get.mock.calls.length).toBeGreaterThan(1);
});
it('edits nullable fields and keeps dialog open on duplicate model code', async () => {
  vi.spyOn(productsApi, 'getAll').mockResolvedValue({ total: 1, data: [product] });
  const update = vi.spyOn(productsApi, 'update').mockRejectedValue(new AxiosError('Conflict', '', undefined, undefined, { status: 409, statusText: '', data: { message: 'Model code already exists' }, headers: {}, config: { headers: new AxiosHeaders() } }));
  await render(); await click('[aria-label="Sửa WM/01"]');
  expect((container.querySelector('#product-description') as HTMLTextAreaElement).value).toBe('');
  await submit();
  expect(update).toHaveBeenCalledWith('one', expect.objectContaining({ modelCode: 'WM/01' }));
  expect(container.querySelector('dialog')!.textContent).toContain('Mã model đã tồn tại');
  update.mockResolvedValue(product); await fill('#product-modelCode', 'WM/02'); await submit();
  expect(container.querySelector('dialog')).toBeNull();
});
it('requires delete confirmation and retains product on server conflict', async () => {
  vi.spyOn(productsApi, 'getAll').mockResolvedValue({ total: 1, data: [product] });
  const remove = vi.spyOn(productsApi, 'remove').mockRejectedValue(new AxiosError('Conflict', '', undefined, undefined, { status: 409, statusText: '', data: { message: 'Product is referenced by support tickets and cannot be deleted' }, headers: {}, config: { headers: new AxiosHeaders() } }));
  await render(); await click('[aria-label="Xóa WM/01"]');
  expect(remove).not.toHaveBeenCalled();
  await click('.product-dialog-footer button[type="button"]');
  expect(remove).not.toHaveBeenCalled();
  await click('[aria-label="Xóa WM/01"]'); await submit();
  expect(container.textContent).toContain('Không thể xóa sản phẩm đang được sử dụng');
  expect(container.querySelector('tbody')!.textContent).toContain('WM/01');
  remove.mockResolvedValue(); await submit();
  expect(container.querySelector('dialog')).toBeNull();
});
it('enforces backend product field lengths and category enumeration', () => {
  expect(validateProduct({ modelCode: ' ', name: 'a'.repeat(256), category: 'invalid' as never, manufacturer: 'a'.repeat(256), description: '' })).toHaveProperty('category');
  expect(Object.keys(validateProduct({ modelCode: '', name: '', category: 'washing_machine', manufacturer: '', description: '' }))).toEqual(['modelCode', 'name']);
});

it('shows loading then network failure and recovers after retry', async () => {
  let reject!: (reason: unknown) => void;
  const get = vi.spyOn(productsApi, 'getAll').mockImplementationOnce(() => new Promise((_resolve, fail) => { reject = fail; }));
  await render();
  expect(container.textContent).toContain('Đang tải sản phẩm');
  await act(async () => { reject(new AxiosError('Network error')); await new Promise(resolve => setTimeout(resolve, 30)); });
  expect(container.querySelector('[role="alert"]')!.textContent).toContain('Không thể kết nối máy chủ');
  get.mockResolvedValue({ total: 1, data: [product] });
  await click('.product-error button');
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 30)); });
  expect(container.querySelector('tbody')!.textContent).toContain('WM/01');
});
it('locks save and close while mutation is pending and restores focus on cancel', async () => {
  vi.spyOn(productsApi, 'getAll').mockResolvedValue({ total: 1, data: [product] });
  let finish!: (value: Product) => void;
  const create = vi.spyOn(productsApi, 'create').mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  await render(); await click('.page-heading button');
  expect(document.activeElement?.id).toBe('product-modelCode');
  await fill('#product-modelCode', 'LOCK'); await fill('#product-name', 'Pending test'); await submit();
  expect((container.querySelector('.product-dialog-header button') as HTMLButtonElement).disabled).toBe(true);
  expect((container.querySelector('.product-dialog-footer button') as HTMLButtonElement).disabled).toBe(true);
  await submit();
  expect(create).toHaveBeenCalledTimes(1);
  await act(async () => { finish(product); await new Promise(resolve => setTimeout(resolve, 30)); });
  expect(container.querySelector('dialog')).toBeNull();
});
it('sends product DTO using camelCase and accepts empty DELETE responses', async () => {
  const input = { modelCode: 'TEST', name: 'Test', category: 'washing_machine' as const, manufacturer: '', description: '' };
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: product });
  const patch = vi.spyOn(api, 'patch').mockResolvedValue({ data: product });
  const remove = vi.spyOn(api, 'delete').mockResolvedValue({ status: 204, data: '' });
  await productsApi.create(input); await productsApi.update('one', input);
  await expect(productsApi.remove('one')).resolves.toBeUndefined();
  expect(post).toHaveBeenCalledWith('/products', input);
  expect(patch).toHaveBeenCalledWith('/products/one', input);
  expect(remove).toHaveBeenCalledWith('/products/one');
});

it('shows registration success and returns the registered email to login after API 201', async () => {
  useAuthStore.getState().logout();
  const post = vi.spyOn(api, 'post').mockResolvedValue({ status: 201, data: { access_token: 'new-user-token', user: { id: 'new-user', email: 'new@example.com', fullName: 'New User', role: 'user' } } });
  const { MemoryRouter, useLocation } = await import('react-router-dom');
  const { default: Register } = await import('./pages/Register');
  function Probe() { const location = useLocation(); return <output data-path={location.pathname} data-email={location.state?.email} />; }
  await act(async () => root.render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/register']}><Register /><Probe /></MemoryRouter></QueryClientProvider>));
  await fill('#full-name', 'New User');
  await fill('#register-email', 'new@example.com');
  await fill('#new-password', 'ValidPassword123!');
  await fill('#confirm-password', 'ValidPassword123!');
  await act(async () => {
    container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    await new Promise(resolve => setTimeout(resolve, 30));
  });
  expect(post).toHaveBeenCalledWith('/auth/register', { fullName: 'New User', email: 'new@example.com', password: 'ValidPassword123!' });
  expect(container.querySelector('[role="status"]')!.textContent).toContain('Đăng ký thành công');
  expect(useAuthStore.getState().token).toBeNull();
  await act(async () => (container.querySelector('[role="status"] a') as HTMLAnchorElement).click());
  expect(container.querySelector('output')!.getAttribute('data-path')).toBe('/login');
  expect(container.querySelector('output')!.getAttribute('data-email')).toBe('new@example.com');
});
