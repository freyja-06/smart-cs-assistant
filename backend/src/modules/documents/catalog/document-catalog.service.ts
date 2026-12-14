import { Injectable } from '@nestjs/common';
import { DocumentCatalogRepository } from './document-catalog.repository.js';
import type {
  CatalogCorpusRow,
  CatalogOperationalCounts,
  DocumentCatalogEntry,
  DocumentCatalogSnapshot,
} from './document-catalog.types.js';

export const normalizeFileName = (fileName: string): string =>
  fileName
    .toLowerCase()
    .replace(/\.[a-z0-9]+$/i, '')
    .replace(/[_\s-]+/g, ' ')
    .trim();

export const isRetrievalReady = (
  status: string,
  totalChunks: number,
  indexedChunks: number,
): boolean =>
  status === 'completed' && totalChunks > 0 && indexedChunks === totalChunks;

@Injectable()
export class DocumentCatalogService {
  constructor(private readonly repository: DocumentCatalogRepository) {}

  async buildSnapshot(): Promise<DocumentCatalogSnapshot> {
    const aggregate = await this.repository.loadCorpusAggregate();
    const rows = Array.isArray(aggregate) ? aggregate : aggregate.rows;
    const version = Array.isArray(aggregate) ? `txid:${Date.now()}` : aggregate.version;
    const generatedAt = new Date().toISOString();

    const operationalCounts: CatalogOperationalCounts = {
      pending: 0,
      processing: 0,
      failed: 0,
    };

    let retrievalReadyCount = 0;
    const documentIds = new Set<string>();

    const entries: DocumentCatalogEntry[] = rows.map((row: CatalogCorpusRow) => {
      if (!row.document_id || documentIds.has(row.document_id)) {
        throw new Error(`Duplicate catalog document: ${row.document_id}`);
      }
      documentIds.add(row.document_id);

      if (!row.file_name || !row.doc_type) {
        throw new Error(`Malformed catalog document: ${row.document_id}`);
      }
      if (
        !Number.isInteger(row.total_chunks) ||
        row.total_chunks < 0 ||
        !Number.isInteger(row.indexed_chunks) ||
        row.indexed_chunks < 0
      ) {
        throw new Error(`Malformed chunk counts for document ${row.document_id}`);
      }
      if (!['pending', 'processing', 'completed', 'failed'].includes(row.doc_status)) {
        throw new Error(`Invalid catalog status for document ${row.document_id}`);
      }

      if (row.indexed_chunks > row.total_chunks) {
        throw new Error(
          `Corrupt aggregate for document ${row.document_id}: Indexed chunks cannot exceed total chunks (${row.indexed_chunks} > ${row.total_chunks})`,
        );
      }

      const retrievalReady = isRetrievalReady(
        row.doc_status,
        row.total_chunks,
        row.indexed_chunks,
      );

      if (retrievalReady) {
        retrievalReadyCount += 1;
      }

      if (row.doc_status === 'pending') operationalCounts.pending += 1;
      if (row.doc_status === 'processing') operationalCounts.processing += 1;
      if (row.doc_status === 'failed') operationalCounts.failed += 1;

      return {
        document_id: row.document_id,
        file_name: row.file_name,
        normalized_file_name: normalizeFileName(row.file_name),
        doc_type: row.doc_type,
        manufacturer: row.manufacturer,
        brand: row.manufacturer,
        product_model: row.product_model,
        product_name: row.product_name ?? null,
        category: row.category,
        section_titles: row.section_titles,
        total_chunks: row.total_chunks,
        indexed_chunks: row.indexed_chunks,
        status: row.doc_status,
        retrieval_ready: retrievalReady,
      };
    });

    const snapshot: DocumentCatalogSnapshot = {
      version,
      generated_at: generatedAt,
      total_documents: entries.length,
      retrieval_ready_count: retrievalReadyCount,
      operational_counts: operationalCounts,
      entries,
    };

    return snapshot;
  }
}
