import { describe, expect, it, vi } from 'vitest';
import type { ConfigService } from '@nestjs/config';
import { DocumentCatalogInternalController } from './document-catalog.internal.controller.js';
import type { DocumentCatalogRefreshService } from './document-catalog-refresh.service.js';
import type { DocumentCatalogService } from './document-catalog.service.js';
import type { DocumentCatalogSnapshot } from './document-catalog.types.js';

const snapshot: DocumentCatalogSnapshot = {
  version: 'txid:built-on-demand',
  generated_at: '2026-11-25T00:00:00.000Z',
  total_documents: 1,
  retrieval_ready_count: 1,
  operational_counts: { pending: 0, processing: 0, failed: 0 },
  entries: [],
};

describe('DocumentCatalogInternalController', () => {
  it('builds a snapshot on demand when publication has not populated the cache', async () => {
    const config = {
      get: vi.fn().mockReturnValue('test-secret'),
    } as unknown as ConfigService;
    const refresh = {
      getLastSuccessfulSnapshot: vi.fn().mockReturnValue(null),
    } as unknown as DocumentCatalogRefreshService;
    const catalog = {
      buildSnapshot: vi.fn().mockResolvedValue(snapshot),
    } as unknown as DocumentCatalogService;
    const controller = new DocumentCatalogInternalController(
      config,
      refresh,
      catalog,
    );

    const result =
      await controller.getLastSuccessfulSnapshot('Bearer test-secret');

    expect(result).toEqual(snapshot);
    expect(catalog.buildSnapshot).toHaveBeenCalledTimes(1);
  });

  it('returns the published snapshot without rebuilding it', async () => {
    const config = {
      get: vi.fn().mockReturnValue('test-secret'),
    } as unknown as ConfigService;
    const refresh = {
      getLastSuccessfulSnapshot: vi.fn().mockReturnValue(snapshot),
    } as unknown as DocumentCatalogRefreshService;
    const catalog = {
      buildSnapshot: vi.fn(),
    } as unknown as DocumentCatalogService;
    const controller = new DocumentCatalogInternalController(
      config,
      refresh,
      catalog,
    );

    const result =
      await controller.getLastSuccessfulSnapshot('Bearer test-secret');

    expect(result).toEqual(snapshot);
    expect(catalog.buildSnapshot).not.toHaveBeenCalled();
  });
});
