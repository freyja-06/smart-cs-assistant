import { describe, expect, it, vi } from 'vitest';
import { DocumentCatalogService } from './document-catalog.service.js';
import type { DocumentCatalogRepository } from './document-catalog.repository.js';
import type { CatalogCorpusRow } from './document-catalog.types.js';

describe('DocumentCatalogService', () => {
  it('builds a validated complete snapshot with correct readiness and operational counts', async () => {
    const rows: CatalogCorpusRow[] = [
      {
        document_id: 'doc-ready-1',
        file_name: 'LG_Washer_Manual.pdf',
        doc_type: 'manual',
        doc_status: 'completed',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: 'T2310VBTN',
        product_name: 'Máy giặt lồng đứng LG Inverter 10kg T2310VBTN',
        manufacturer: 'LG',
        category: 'Washing Machine',
        section_titles: ['Troubleshooting'],
        total_chunks: 10,
        indexed_chunks: 10,
      },
      {
        document_id: 'doc-ready-2',
        file_name: 'Philips_AirFryer_Warranty.docx',
        doc_type: 'warranty_policy',
        doc_status: 'completed',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: null,
        manufacturer: 'Philips',
        category: 'Kitchen',
        section_titles: ['Coverage'],
        total_chunks: 5,
        indexed_chunks: 5,
      },
      {
        document_id: 'doc-completed-zero-chunks',
        file_name: 'Zero_Chunks.pdf',
        doc_type: 'manual',
        doc_status: 'completed',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: null,
        manufacturer: null,
        category: null,
        section_titles: [],
        total_chunks: 0,
        indexed_chunks: 0,
      },
      {
        document_id: 'doc-completed-partial',
        file_name: 'Partial_Embeddings.pdf',
        doc_type: 'manual',
        doc_status: 'completed',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: null,
        manufacturer: null,
        category: null,
        section_titles: ['Overview'],
        total_chunks: 4,
        indexed_chunks: 2,
      },
      {
        document_id: 'doc-processing',
        file_name: 'Ongoing.pdf',
        doc_type: 'manual',
        doc_status: 'processing',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: null,
        manufacturer: null,
        category: null,
        section_titles: [],
        total_chunks: 6,
        indexed_chunks: 6,
      },
      {
        document_id: 'doc-pending',
        file_name: 'Queued.pdf',
        doc_type: 'manual',
        doc_status: 'pending',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: null,
        manufacturer: null,
        category: null,
        section_titles: [],
        total_chunks: 0,
        indexed_chunks: 0,
      },
      {
        document_id: 'doc-failed',
        file_name: 'Failed.pdf',
        doc_type: 'manual',
        doc_status: 'failed',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: null,
        manufacturer: null,
        category: null,
        section_titles: [],
        total_chunks: 2,
        indexed_chunks: 0,
      },
    ];

    const repository: Partial<DocumentCatalogRepository> = {
      loadCorpusAggregate: vi.fn().mockResolvedValue(rows),
    };

    const service = new DocumentCatalogService(repository as DocumentCatalogRepository);
    const snapshot = await service.buildSnapshot();

    expect(snapshot.total_documents).toBe(7);
    expect(snapshot.retrieval_ready_count).toBe(2);
    expect(snapshot.operational_counts).toEqual({
      pending: 1,
      processing: 1,
      failed: 1,
    });

    const readyEntry = snapshot.entries.find((entry) => entry.document_id === 'doc-ready-1');
    expect(readyEntry?.retrieval_ready).toBe(true);
    expect(readyEntry?.normalized_file_name).toBe('lg washer manual');
    expect(readyEntry?.brand).toBe('LG');
    expect(readyEntry?.product_name).toBe('Máy giặt lồng đứng LG Inverter 10kg T2310VBTN');

    const zeroEntry = snapshot.entries.find(
      (entry) => entry.document_id === 'doc-completed-zero-chunks',
    );
    expect(zeroEntry?.retrieval_ready).toBe(false);
    expect(zeroEntry?.product_name).toBeNull();

    const partialEntry = snapshot.entries.find(
      (entry) => entry.document_id === 'doc-completed-partial',
    );
    expect(partialEntry?.retrieval_ready).toBe(false);

    const processingEntry = snapshot.entries.find(
      (entry) => entry.document_id === 'doc-processing',
    );
    expect(processingEntry?.retrieval_ready).toBe(false);

    const failedEntry = snapshot.entries.find((entry) => entry.document_id === 'doc-failed');
    expect(failedEntry?.retrieval_ready).toBe(false);
  });

  it('rejects duplicate or malformed aggregate rows before publication', async () => {
    const repository: Partial<DocumentCatalogRepository> = {
      loadCorpusAggregate: vi.fn().mockResolvedValue([
        {
          document_id: 'duplicate',
          file_name: 'One.pdf',
          doc_type: 'manual',
          doc_status: 'completed',
          created_at: new Date(),
          product_model: null,
          manufacturer: null,
          category: null,
          section_titles: [],
          total_chunks: 1,
          indexed_chunks: 1,
        },
        {
          document_id: 'duplicate',
          file_name: 'Two.pdf',
          doc_type: 'manual',
          doc_status: 'completed',
          created_at: new Date(),
          product_model: null,
          manufacturer: null,
          category: null,
          section_titles: [],
          total_chunks: 1,
          indexed_chunks: 1,
        },
      ]),
    };

    const service = new DocumentCatalogService(repository as DocumentCatalogRepository);
    await expect(service.buildSnapshot()).rejects.toThrow(/Duplicate catalog document/);
  });

  it('rejects corrupt aggregate data when indexed chunks exceed total chunks', async () => {
    const repository: Partial<DocumentCatalogRepository> = {
      loadCorpusAggregate: vi.fn().mockResolvedValue([
        {
          document_id: 'bad-row',
          file_name: 'Broken.pdf',
          doc_type: 'manual',
          doc_status: 'completed',
          created_at: new Date(),
          product_model: null,
          manufacturer: null,
          category: null,
          section_titles: [],
          total_chunks: 2,
          indexed_chunks: 3,
        },
      ]),
    };

    const service = new DocumentCatalogService(repository as DocumentCatalogRepository);
    await expect(service.buildSnapshot()).rejects.toThrow(
      /Indexed chunks cannot exceed total chunks/,
    );
  });
});
