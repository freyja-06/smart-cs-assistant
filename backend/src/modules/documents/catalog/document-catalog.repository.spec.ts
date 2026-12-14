import { describe, expect, it, vi } from 'vitest';
import { DataSource } from 'typeorm';
import { DocumentCatalogRepository } from './document-catalog.repository.js';

describe('DocumentCatalogRepository', () => {
  it('executes exactly one raw aggregate query and parses chunks/sections safely', async () => {
    const rawRows = [
      {
        catalog_version: '42',
        document_id: 'doc-completed-ready',
        file_name: 'LG_Washer_Manual.pdf',
        doc_type: 'manual',
        doc_status: 'completed',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: 'T2310VBTN',
        product_name: 'Máy giặt lồng đứng LG Inverter 10kg T2310VBTN',
        manufacturer: 'LG',
        category: 'Washing Machine',
        chunk_model: null,
        chunk_manufacturer: null,
        chunk_category: null,
        total_chunks: '3',
        indexed_chunks: '3',
        section_titles: ['Troubleshooting', 'Error Codes', 'Troubleshooting'],
      },
      {
        catalog_version: '42',
        document_id: 'doc-zero-chunks',
        file_name: 'Empty_Manual.pdf',
        doc_type: 'manual',
        doc_status: 'completed',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: null,
        manufacturer: null,
        category: null,
        chunk_model: null,
        chunk_manufacturer: null,
        chunk_category: null,
        total_chunks: '0',
        indexed_chunks: '0',
        section_titles: [],
      },
      {
        catalog_version: '42',
        document_id: 'doc-metadata-ambiguous',
        file_name: 'Conflicting_Metadata.pdf',
        doc_type: 'manual',
        doc_status: 'completed',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: null,
        manufacturer: null,
        category: null,
        chunk_model: ['ABC-1', 'XYZ-2'],
        chunk_manufacturer: ['Sony', 'LG'],
        chunk_category: ['TV'],
        total_chunks: '2',
        indexed_chunks: '2',
        section_titles: ['Specs'],
      },
      {
        catalog_version: '42',
        document_id: 'doc-failed',
        file_name: 'Broken.pdf',
        doc_type: 'manual',
        doc_status: 'failed',
        created_at: new Date('2026-11-20T00:00:00Z'),
        product_model: null,
        manufacturer: null,
        category: null,
        chunk_model: null,
        chunk_manufacturer: null,
        chunk_category: null,
        total_chunks: '4',
        indexed_chunks: '1',
        section_titles: null,
      },
    ];

    const queryMock = vi.fn().mockResolvedValue(rawRows);
    const dataSource = {
      query: queryMock,
      transaction: vi.fn(async (cb: (manager: { query: typeof queryMock }) => unknown) =>
        cb({ query: queryMock }),
      ),
    } as unknown as DataSource;

    const repository = new DocumentCatalogRepository(dataSource);
    const result = await repository.loadCorpusAggregate();

    expect(queryMock).toHaveBeenCalledTimes(1);
    const sql = String(queryMock.mock.calls[0]?.[0] ?? '');

    expect(sql).toContain('knowledge_documents');
    expect(sql).toContain('LEFT JOIN products');
    expect(sql).toContain('products.name AS product_name');
    expect(sql).toContain('FROM document_chunks');
    expect(sql).toContain('COUNT(document_chunks.id)');
    expect(sql).toContain('FILTER (WHERE document_chunks.embedding IS NOT NULL)');
    expect(sql).not.toMatch(/SELECT\s+.*document_chunks\.content/i);

    expect(result.version).toBe('txid:42');
    expect(result.rows).toHaveLength(4);

    const readyDoc = result.rows.find((item) => item.document_id === 'doc-completed-ready');
    expect(readyDoc?.total_chunks).toBe(3);
    expect(readyDoc?.indexed_chunks).toBe(3);
    expect(readyDoc?.product_model).toBe('T2310VBTN');
    expect(readyDoc?.product_name).toBe('Máy giặt lồng đứng LG Inverter 10kg T2310VBTN');
    expect(readyDoc?.section_titles).toEqual(['Error Codes', 'Troubleshooting']);

    const zeroDoc = result.rows.find((item) => item.document_id === 'doc-zero-chunks');
    expect(zeroDoc?.total_chunks).toBe(0);
    expect(zeroDoc?.indexed_chunks).toBe(0);

    const ambiguousDoc = result.rows.find((item) => item.document_id === 'doc-metadata-ambiguous');
    expect(ambiguousDoc?.product_model).toBeNull();
    expect(ambiguousDoc?.manufacturer).toBeNull();
    expect(ambiguousDoc?.category).toBe('TV');
  });

  it('preserves a valid version for an empty corpus without inventing a document', async () => {
    const queryMock = vi.fn().mockResolvedValue([
      {
        catalog_version: '77',
        document_id: null,
        file_name: null,
        doc_type: null,
        doc_status: null,
        created_at: null,
        product_model: null,
        manufacturer: null,
        category: null,
        chunk_model: null,
        chunk_manufacturer: null,
        chunk_category: null,
        total_chunks: '0',
        indexed_chunks: '0',
        section_titles: null,
      },
    ]);
    const repository = new DocumentCatalogRepository({ query: queryMock } as unknown as DataSource);

    await expect(repository.loadCorpusAggregate()).resolves.toEqual({ version: 'txid:77', rows: [] });
  });

  it('fails fast on database failure rather than fabricating an empty catalog', async () => {
    const dataSource = {
      query: vi.fn().mockRejectedValue(new Error('connection terminated')),
      transaction: vi.fn(async (cb: (manager: { query: ReturnType<typeof vi.fn> }) => unknown) =>
        cb({ query: vi.fn().mockRejectedValue(new Error('connection terminated')) }),
      ),
    } as unknown as DataSource;

    const repository = new DocumentCatalogRepository(dataSource);
    await expect(repository.loadCorpusAggregate()).rejects.toThrow('connection terminated');
  });
});
