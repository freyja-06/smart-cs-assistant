import { describe, expect, it, vi } from 'vitest';
import { DocumentCatalogRefreshService } from './document-catalog-refresh.service.js';
import type { DocumentCatalogService } from './document-catalog.service.js';
import type { DocumentCatalogSnapshot } from './document-catalog.types.js';
import type { CatalogSnapshotPublisher } from './document-catalog.types.js';

const snapshot = (version: string): DocumentCatalogSnapshot => ({
  version,
  generated_at: new Date().toISOString(),
  total_documents: 1,
  retrieval_ready_count: 1,
  operational_counts: { pending: 0, processing: 0, failed: 0 },
  entries: [],
});

describe('DocumentCatalogRefreshService', () => {
  it('schedules refresh asynchronously and coalesces concurrent requests', async () => {
    let releaseBuild!: () => void;
    const buildGate = new Promise<void>((resolve) => {
      releaseBuild = resolve;
    });
    const buildSnapshot = vi
      .fn()
      .mockImplementationOnce(async () => {
        await buildGate;
        return snapshot('catalog-1');
      })
      .mockResolvedValue(snapshot('catalog-2'));
    const publish = vi.fn().mockResolvedValue(undefined);
    const service = new DocumentCatalogRefreshService(
      { buildSnapshot } as unknown as DocumentCatalogService,
      { publish } as CatalogSnapshotPublisher,
    );

    service.requestRefresh('ingestion-completed');
    service.requestRefresh('product-updated');

    expect(buildSnapshot).not.toHaveBeenCalled();
    await vi.waitFor(() => expect(buildSnapshot).toHaveBeenCalledTimes(1));

    service.requestRefresh('document-deleted');
    releaseBuild();

    await vi.waitFor(() => expect(buildSnapshot).toHaveBeenCalledTimes(2));
    await vi.waitFor(() => expect(publish).toHaveBeenCalledTimes(2));
  });

  it('captures refresh failures and keeps the last successful status', async () => {
    const buildSnapshot = vi.fn().mockResolvedValue(snapshot('catalog-1'));
    const publish = vi.fn().mockRejectedValue(new Error('AI unavailable'));
    const service = new DocumentCatalogRefreshService(
      { buildSnapshot } as unknown as DocumentCatalogService,
      { publish } as CatalogSnapshotPublisher,
    );

    await service.refreshNow();

    expect(service.getRefreshStatus()).toMatchObject({
      state: 'failed',
      last_error_class: 'Error',
      version: null,
    });
  });
});
