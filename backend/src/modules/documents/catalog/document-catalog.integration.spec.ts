import { describe, expect, it, vi } from 'vitest';
import { DocumentCatalogRefreshService } from './document-catalog-refresh.service.js';
import { DocumentCatalogService } from './document-catalog.service.js';
import type {
  CatalogCorpusAggregate,
  CatalogCorpusRow,
  DocumentCatalogSnapshot,
} from './document-catalog.types.js';

const row = (id: string, status: CatalogCorpusRow['doc_status'] = 'completed'): CatalogCorpusRow => ({
  document_id: id,
  file_name: `${id}.pdf`,
  doc_type: 'manual',
  doc_status: status,
  created_at: new Date('2026-11-22T00:00:00Z'),
  product_model: null,
  manufacturer: 'LG',
  category: 'Washing Machine',
  section_titles: ['Overview'],
  total_chunks: status === 'completed' ? 1 : 0,
  indexed_chunks: status === 'completed' ? 1 : 0,
});

describe('document catalog lifecycle seam', () => {
  it('publishes one complete snapshot containing the existing and newly completed corpus', async () => {
    const aggregate: CatalogCorpusAggregate = {
      version: 'txid:900',
      rows: [row('old-doc'), row('new-doc')],
    };
    const catalog = new DocumentCatalogService({
      loadCorpusAggregate: vi.fn().mockResolvedValue(aggregate),
    } as never);
    const publish = vi.fn().mockResolvedValue(undefined);
    const refresh = new DocumentCatalogRefreshService(
      catalog,
      { publish } as never,
    );

    await refresh.refreshNow();

    const snapshot = publish.mock.calls[0]?.[0] as DocumentCatalogSnapshot;
    expect(snapshot.version).toBe('txid:900');
    expect(snapshot.entries.map((entry) => entry.document_id)).toEqual(['old-doc', 'new-doc']);
    expect(refresh.getRefreshStatus()).toMatchObject({
      state: 'succeeded',
      version: 'txid:900',
      total_documents: 2,
      retrieval_ready_count: 2,
    });
  });

  it('keeps the last successful snapshot when publication fails', async () => {
    const buildSnapshot = vi
      .fn()
      .mockResolvedValueOnce({
        version: 'txid:901',
        generated_at: '2026-11-22T00:00:00.000Z',
        total_documents: 1,
        retrieval_ready_count: 1,
        operational_counts: { pending: 0, processing: 0, failed: 0 },
        entries: [],
      })
      .mockResolvedValueOnce({
        version: 'txid:902',
        generated_at: '2026-11-22T00:01:00.000Z',
        total_documents: 2,
        retrieval_ready_count: 2,
        operational_counts: { pending: 0, processing: 0, failed: 0 },
        entries: [],
      });
    const publish = vi.fn()
      .mockResolvedValueOnce(undefined)
      .mockRejectedValueOnce(new Error('AI unavailable'));
    const refresh = new DocumentCatalogRefreshService(
      { buildSnapshot } as never,
      { publish } as never,
    );

    await refresh.refreshNow();
    await refresh.refreshNow();

    expect(refresh.getLastSuccessfulSnapshot()?.version).toBe('txid:901');
    expect(refresh.getRefreshStatus()).toMatchObject({ state: 'failed', version: 'txid:901' });
  });
});
