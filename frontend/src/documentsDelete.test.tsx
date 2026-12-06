// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import DocumentTable from './components/DocumentTable';
import { documentsApi } from './services/documents';
import { api } from './lib/api';
import type { KnowledgeDocument, IngestionProgressEvent } from './types/document';
let root: Root; let container: HTMLDivElement; let client: QueryClient;
let rows: KnowledgeDocument[];
const doc: KnowledgeDocument = { id: 'qa-doc', fileName: 'qa-only.pdf', docType: 'manual', productId: null, status: 'completed', progress: 100, errorMessage: null, uploadedById: 'qa', createdAt: '', updatedAt: '' };
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value: function(this: HTMLDialogElement) { this.setAttribute('open', ''); } });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', { configurable: true, value: function(this: HTMLDialogElement) { this.removeAttribute('open'); } });
  rows = [{ ...doc }];
  vi.spyOn(documentsApi, 'getAll').mockImplementation(async () => ({ data: [...rows], total: rows.length }));
  vi.spyOn(documentsApi, 'subscribeProgressStream').mockReturnValue(() => {});
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
});
afterEach(async () => { await act(async () => root.unmount()); container.remove(); client.clear(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
async function settle() { await act(async () => { await new Promise(resolve => setTimeout(resolve, 30)); }); }
async function render() { await act(async () => root.render(<QueryClientProvider client={client}><DocumentTable products={[]} /></QueryClientProvider>)); await settle(); }
async function click(selector: string) { await act(async () => (container.querySelector(selector) as HTMLButtonElement).click()); await settle(); }
it('requires confirmation, identifies file and cancels without deletion', async () => {
  const remove = vi.spyOn(documentsApi, 'deleteDocument').mockResolvedValue();
  await render(); await click('.document-delete-button');
  expect(container.querySelector('dialog')?.textContent).toContain('Toàn bộ dữ liệu trích xuất (chunks) liên quan cũng sẽ bị xóa khỏi hệ thống AI.');
  expect(container.querySelector('dialog')?.textContent).toContain('qa-only.pdf');
  expect(document.activeElement).toBe(container.querySelector('[data-cancel]'));
  await click('[data-cancel]');
  expect(remove).not.toHaveBeenCalled();
  expect(container.querySelector('tbody')?.textContent).toContain('qa-only.pdf');
});
it('deletes once, refreshes the list and announces success', async () => {
  const remove = vi.spyOn(documentsApi, 'deleteDocument').mockImplementation(async () => { rows = []; });
  const refresh = vi.spyOn(client, 'invalidateQueries');
  await render(); await click('.document-delete-button'); await click('.document-delete-confirm');
  expect(remove).toHaveBeenCalledExactlyOnceWith('qa-doc');
  expect(refresh).toHaveBeenCalledWith({ queryKey: ['documents'] });
  expect(container.querySelector('tbody')?.textContent).not.toContain('qa-only.pdf');
  expect(container.querySelector('.document-toast')?.textContent).toContain('Đã xóa tài liệu');
  expect(container.querySelector('dialog')).toBeNull();
});
it('locks cancel and repeated confirmation while request is pending', async () => {
  let release!: () => void;
  const remove = vi.spyOn(documentsApi, 'deleteDocument').mockImplementation(() => new Promise<void>(resolve => { release = resolve; }));
  await render(); await click('.document-delete-button'); await click('.document-delete-confirm');
  expect((container.querySelector('[data-cancel]') as HTMLButtonElement).disabled).toBe(true);
  expect(container.querySelector('dialog')?.textContent).toContain('Đang xóa');
  await click('.document-delete-confirm');
  await act(async () => container.querySelector('dialog')!.dispatchEvent(new Event('cancel', { cancelable: true })));
  expect(container.querySelector('dialog')).not.toBeNull();
  expect(remove).toHaveBeenCalledTimes(1);
  rows = []; await act(async () => release()); await settle();
});
it('keeps the row and dialog on failure then allows retry', async () => {
  vi.spyOn(documentsApi, 'deleteDocument').mockRejectedValueOnce(new Error('Server unavailable')).mockImplementationOnce(async () => { rows = []; });
  await render(); await click('.document-delete-button'); await click('.document-delete-confirm');
  expect(container.querySelector('dialog [role=alert]')?.textContent).toContain('Server unavailable');
  expect(container.querySelector('tbody')?.textContent).toContain('qa-only.pdf');
  expect(container.querySelector('.document-toast')).toBeNull();
  await click('.document-delete-confirm');
  expect(container.querySelector('dialog')).toBeNull();
});
it('uses encoded DELETE endpoint and accepts an empty 204 response', async () => {
  const remove = vi.spyOn(api, 'delete').mockResolvedValue({ status: 204 });
  await expect(documentsApi.deleteDocument('qa/id')).resolves.toBeUndefined();
  expect(remove).toHaveBeenCalledWith('/documents/qa%2Fid');
});
it('SSE updates badge, progress and filters together and unsubscribes at completion', async () => {
  rows = [{ ...doc, status: 'processing', progress: 15 }];
  vi.spyOn(documentsApi, 'getStatus').mockResolvedValue({ id: doc.id, status: 'processing', progress: 15, errorMessage: null });
  let update!: (event: IngestionProgressEvent) => void;
  const unsubscribe = vi.fn();
  vi.mocked(documentsApi.subscribeProgressStream).mockImplementation((_id, callback) => { update = callback; return unsubscribe; });
  await render();
  await act(async () => update({ documentId: doc.id, status: 'completed', progress: 100 }));
  await settle();
  expect(container.querySelector('.document-badge')?.textContent).toBe('Hoàn tất');
  expect(container.querySelector('progress')?.value).toBe(100);
  expect(unsubscribe).toHaveBeenCalledTimes(1);
  await act(async () => {
    const select = container.querySelectorAll('.document-filters select')[2] as HTMLSelectElement;
    select.value = 'processing'; select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  expect(container.querySelector('tbody')?.textContent).toContain('Không có tài liệu phù hợp');
});
