// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError, type AxiosAdapter, type InternalAxiosRequestConfig } from 'axios';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import AdminDocuments from './pages/admin/AdminDocuments';
import { api } from './lib/api';
import { useAuthStore } from './store/authStore';
import type { KnowledgeDocument } from './types/document';

let root: Root;
let container: HTMLDivElement;
let client: QueryClient;
let originalAdapter: typeof api.defaults.adapter;
let documents: KnowledgeDocument[];
let uploads: InternalAxiosRequestConfig[];
let listCalls: number;
let failStatus: number | undefined;
let releaseUpload: (() => void) | undefined;
let holdUpload: boolean;
const productId = '11111111-1111-4111-8111-111111111111';

const adapter: AxiosAdapter = async config => {
  if (config.url === '/products') return { config, status: 200, statusText: 'OK', headers: {}, data: { data: [{ id: productId, modelCode: 'QA-MODEL', name: 'Test product', category: 'washing_machine' }], total: 1 } };
  if (config.url === '/documents') {
    listCalls++;
    return { config, status: 200, statusText: 'OK', headers: {}, data: { data: [...documents], total: documents.length } };
  }
  if (config.url === '/documents/upload') {
    uploads.push(config);
    if (holdUpload) await new Promise<void>(resolve => { releaseUpload = resolve; });
    if (failStatus) {
      throw new AxiosError('Upload rejected', 'ERR_BAD_RESPONSE', config, undefined, { config, status: failStatus, statusText: 'Rejected', headers: {}, data: {} });
    }
    const form = config.data as FormData;
    const doc: KnowledgeDocument = {
      id: crypto.randomUUID(), fileName: (form.get('file') as File).name, docType: 'manual',
      productId: String(form.get('productId')), status: 'completed', progress: 100,
      errorMessage: null, uploadedById: 'admin', createdAt: new Date().toISOString(), updatedAt: new Date().toISOString(),
    };
    documents.push(doc);
    return { config, status: 202, statusText: 'Accepted', headers: {}, data: doc };
  }
  throw new Error('Unexpected request: ' + config.url);
};
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  originalAdapter = api.defaults.adapter;
  api.defaults.adapter = adapter;
  documents = []; uploads = []; listCalls = 0; failStatus = undefined; holdUpload = false; releaseUpload = undefined;
  useAuthStore.getState().setSession({ access_token: 'qa-jwt', token_type: 'bearer', user: { id: 'admin', email: 'qa@example.test', full_name: 'QA', role: 'admin' } });
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
});
afterEach(async () => {
  await act(async () => root.unmount());
  api.defaults.adapter = originalAdapter; client.clear(); container.remove();
  useAuthStore.getState().logout(); vi.unstubAllGlobals();
});
async function flush() { await act(async () => { await new Promise(resolve => setTimeout(resolve, 35)); }); }
async function render() {
  await act(async () => root.render(<QueryClientProvider client={client}><AdminDocuments /></QueryClientProvider>));
  await flush();
  await act(async () => {
    const select = container.querySelector('#document-product') as HTMLSelectElement;
    select.value = productId; select.dispatchEvent(new Event('change', { bubbles: true }));
  });
}
async function drop(name: string) {
  const file = new File(['%PDF-1.7 unit-test fixture, not an E2E document'], name, { type: 'application/pdf' });
  await act(async () => {
    const event = new Event('drop', { bubbles: true, cancelable: true });
    Object.defineProperty(event, 'dataTransfer', { value: {
      files: [file], types: ['Files'], items: [{ kind: 'file', type: file.type, getAsFile: () => file }],
    } });
    container.querySelector('.document-dropzone')!.dispatchEvent(event);
  });
  return file;
}
async function submit() {
  await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  await flush();
}
it('uploads three PDFs sequentially through form and Axios, with JWT and refreshed table', async () => {
  await render();
  for (const name of ['qa-one.pdf', 'qa-two.pdf', 'qa-three.pdf']) {
    const before = listCalls;
    const file = await drop(name);
    expect(container.querySelector('.document-file')?.textContent).toContain(name);
    await submit();
    const config = uploads.at(-1)!;
    expect(api.getUri(config)).toBe('http://localhost:3000/api/v1/documents/upload');
    expect(config.method).toBe('post');
    expect(config.headers.get('Authorization')).toBe('Bearer qa-jwt');
    expect(config.data).toBeInstanceOf(FormData);
    expect(config.data.get('file')).toBe(file);
    expect(config.data.get('docType')).toBe('manual');
    expect(config.data.get('productId')).toBe(productId);
    expect(listCalls).toBeGreaterThan(before);
    expect(container.querySelector('tbody')?.textContent).toContain(name);
    expect(container.querySelector('.document-file')).toBeNull();
  }
  expect(uploads).toHaveLength(3);
  expect(container.querySelectorAll('tbody tr')).toHaveLength(3);
});
it('locks controls and blocks a second submit until upload finishes', async () => {
  holdUpload = true;
  await render(); await drop('pending.pdf'); await submit();
  expect((container.querySelector('.document-submit') as HTMLButtonElement).disabled).toBe(true);
  expect((container.querySelector('#document-type') as HTMLSelectElement).disabled).toBe(true);
  expect((container.querySelector('[aria-label="Xóa file đã chọn"]') as HTMLButtonElement).disabled).toBe(true);
  await submit(); expect(uploads).toHaveLength(1);
  await act(async () => releaseUpload!()); await flush();
  expect(container.querySelector('tbody')?.textContent).toContain('pending.pdf');
});
it('retains the file after server failure and allows retry without adding a phantom row', async () => {
  failStatus = 500;
  await render(); await drop('retry.pdf'); await submit();
  expect(container.querySelector('.document-file')?.textContent).toContain('retry.pdf');
  expect(container.querySelector('[role=alert]')?.textContent).toContain('Không thể tải tài liệu');
  expect(container.querySelector('tbody')?.textContent).not.toContain('retry.pdf');
  failStatus = undefined;
  await submit();
  expect(container.querySelector('tbody')?.textContent).toContain('retry.pdf');
});
it('logs out on a real-client 401 response instead of claiming successful upload', async () => {
  failStatus = 401;
  await render(); await drop('unauthorized.pdf'); await submit();
  expect(useAuthStore.getState().token).toBeNull();
  expect(documents).toHaveLength(0);
  expect(container.querySelector('[role=alert]')?.textContent).toContain('Phiên đăng nhập');
});
