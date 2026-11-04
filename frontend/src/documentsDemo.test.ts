// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
afterEach(() => { vi.unstubAllEnvs(); vi.resetModules(); });
it('supports sample data and mock uploads progressing to completion without Axios', async () => {
  vi.stubEnv('VITE_MOCK_DOCUMENTS', 'true');
  vi.resetModules();
  const { documentsApi, MOCK_DOCUMENTS_ENABLED } = await import('./services/documents');
  const { api } = await import('./lib/api');
  const get = vi.spyOn(api, 'get');
  const post = vi.spyOn(api, 'post');
  expect(MOCK_DOCUMENTS_ENABLED).toBe(true);
  expect((await documentsApi.getAll()).total).toBe(4);
  const document = await documentsApi.upload({ file: new File(['demo'], 'demo.pdf'), docType: 'warranty_policy' });
  expect(document.productId).toBeNull();
  expect(document.status).toBe('pending');
  for (let count = 0; count < 5; count++) await documentsApi.getStatus(document.id);
  expect(await documentsApi.getStatus(document.id)).toMatchObject({ status: 'completed', progress: 100 });
  expect((await documentsApi.getAll({ docType: 'warranty_policy' })).data.some(item => item.id === document.id)).toBe(true);
  expect(get).not.toHaveBeenCalled();
  expect(post).not.toHaveBeenCalled();
  vi.restoreAllMocks();
});