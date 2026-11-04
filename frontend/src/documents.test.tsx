// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import AdminDocuments from './pages/admin/AdminDocuments';
import AuthLayout from './components/AuthLayout';
import { productsApi } from './services/products';
import { documentsApi } from './services/documents';
import { api } from './lib/api';
import { useAuthStore } from './store/authStore';

let root: Root;
let container: HTMLDivElement;
let client: QueryClient;
const user = { id: 'u', full_name: 'User', email: 'u@example.com', role: 'user' as const };
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  container = document.createElement('div'); document.body.append(container);
  root = createRoot(container);
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  vi.spyOn(productsApi, 'getAll').mockResolvedValue({ total: 1, data: [{ id: 'p1', name: 'Máy giặt', modelCode: 'WM01', category: 'washing_machine', manufacturer: null, description: null, createdAt: '', updatedAt: '' }] });
});
afterEach(async () => {
  await act(async () => root.unmount());
  container.remove(); client.clear(); useAuthStore.getState().logout();
  vi.restoreAllMocks(); vi.unstubAllGlobals();
});
async function settle() { await act(async () => { await new Promise(resolve => setTimeout(resolve, 30)); }); }
async function render() {
  await act(async () => root.render(<QueryClientProvider client={client}><AdminDocuments /></QueryClientProvider>));
  await settle();
}
async function choose(file: File) {
  await act(async () => {
    const input = container.querySelector('input[type=file]')!;
    Object.defineProperty(input, 'files', { configurable: true, value: [file] });
    input.dispatchEvent(new Event('change', { bubbles: true }));
  });
}
async function select(id: string, value: string) {
  await act(async () => {
    const input = container.querySelector(id) as HTMLSelectElement;
    input.value = value; input.dispatchEvent(new Event('change', { bubbles: true }));
  });
}
async function submit() {
  await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  await settle();
}
it.each([
  { token: 'jwt', user: null },
  { token: null, user },
  { token: '   ', user },
])('clears inconsistent AuthLayout sessions and persisted storage: %j', async session => {
  useAuthStore.setState(session);
  await act(async () => root.render(<MemoryRouter><AuthLayout kicker="Auth" title="Login" description="Login">Form</AuthLayout></MemoryRouter>));
  expect(useAuthStore.getState().token).toBeNull();
  expect(useAuthStore.getState().user).toBeNull();
  const stored = JSON.parse(localStorage.getItem(useAuthStore.persist.getOptions().name!)!);
  expect(stored.state).toEqual({ token: null, user: null });
});
it('rejects invalid files, displays selection size, and removes the selected file', async () => {
  await render();
  await choose(new File(['text'], 'bad.txt', { type: 'text/plain' }));
  expect(container.querySelector('[role=alert]')?.textContent).toContain('PDF hoặc DOCX');
  await choose(new File(['pdf'], 'manual.pdf', { type: 'application/pdf' }));
  expect(container.querySelector('.document-file')?.textContent).toContain('manual.pdf');
  expect(container.querySelector('.document-file')?.textContent).toContain('KB');
  await act(async () => (container.querySelector('[aria-label="Xóa file đã chọn"]') as HTMLButtonElement).click());
  expect(container.querySelector('.document-file')).toBeNull();
});
it('requires product for manual and sends selected product to upload', async () => {
  const upload = vi.spyOn(documentsApi, 'upload').mockResolvedValue({ id: 'doc', fileName: 'manual.pdf', docType: 'manual', productId: 'p1', status: 'pending', progress: 0, errorMessage: null, uploadedById: 'a', createdAt: '', updatedAt: '' });
  await render();
  expect(container.textContent).toContain('WM01');
  await submit(); expect(upload).not.toHaveBeenCalled();
  const file = new File(['pdf'], 'manual.pdf', { type: 'application/pdf' });
  await choose(file); await submit();
  expect(upload).not.toHaveBeenCalled();
  await select('#document-product', 'p1'); await submit();
  expect(upload).toHaveBeenCalledWith({ file, docType: 'manual', productId: 'p1' }, expect.anything());
  expect(container.querySelector('[role=status]')?.textContent).toContain('Đã tiếp nhận');
  expect(container.querySelector('.document-file')).toBeNull();
});
it('allows general warranty but prevents submitting it after switching back to manual', async () => {
  const upload = vi.spyOn(documentsApi, 'upload').mockRejectedValue(new Error('Upload failed'));
  await render();
  await choose(new File(['docx'], 'warranty.docx', { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' }));
  await select('#document-type', 'warranty_policy');
  expect(container.textContent).toContain('Tài liệu chung / Không gắn model riêng');
  await submit();
  expect(upload.mock.calls[0][0]).not.toHaveProperty('productId');
  expect(container.querySelector('.document-file')).not.toBeNull();
  expect(container.textContent).toContain('Upload failed');
  await select('#document-type', 'manual'); await submit();
  expect(upload).toHaveBeenCalledTimes(1);
});
it('shows product fetch error and retries', async () => {
  vi.mocked(productsApi.getAll).mockRejectedValueOnce(new Error('offline'));
  await render();
  expect(container.textContent).toContain('Không tải được danh sách');
  await act(async () => (container.querySelector('.document-error button') as HTMLButtonElement).click());
  await settle();
  expect(container.textContent).toContain('WM01');
});
it('sends exact multipart DTO and omits absent productId', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { id: 'doc' } });
  const file = new File(['pdf'], 'warranty.pdf', { type: 'application/pdf' });
  await documentsApi.upload({ file, docType: 'warranty_policy' });
  const [url, body] = post.mock.calls[0];
  expect(url).toBe('/documents/upload');
  expect((body as FormData).get('file')).toBe(file);
  expect((body as FormData).get('docType')).toBe('warranty_policy');
  expect((body as FormData).has('productId')).toBe(false);
});
