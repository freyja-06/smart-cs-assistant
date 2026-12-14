import { Injectable } from '@nestjs/common';
import { InjectDataSource } from '@nestjs/typeorm';
import { DataSource } from 'typeorm';
import type {
  CatalogCorpusAggregate,
  CatalogCorpusRow,
  DocumentCatalogStatus,
} from './document-catalog.types.js';

interface RawCatalogRow {
  catalog_version: string | number;
  document_id: string | null;
  file_name: string | null;
  doc_type: string | null;
  doc_status: DocumentCatalogStatus | null;
  created_at: Date | string | null;
  product_model: string | null;
  product_name?: string | null;
  manufacturer: string | null;
  category: string | null;
  chunk_model: string[] | string | null;
  chunk_manufacturer: string[] | string | null;
  chunk_category: string[] | string | null;
  total_chunks: number | string;
  indexed_chunks: number | string;
  section_titles: string[] | string | null;
}

const normalizeValues = (value: string[] | string | null): string[] => {
  if (value === null) return [];
  const values = Array.isArray(value) ? value : [value];
  return [...new Set(values.map((item) => item.trim()).filter(Boolean))];
};

const normalizeNullable = (value: string | null): string | null => {
  if (typeof value !== 'string') return null;
  const normalized = value.trim();
  return normalized || null;
};

const uniqueValueOrNull = (value: string[] | string | null): string | null => {
  const values = normalizeValues(value);
  return values.length === 1 ? values[0] : null;
};

const parseCount = (value: number | string): number => {
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 0) {
    throw new Error(`Invalid catalog aggregate count: ${String(value)}`);
  }
  return parsed;
};

const parseVersion = (value: string | number | undefined): string => {
  if (typeof value !== 'string' && typeof value !== 'number') {
    throw new Error('Catalog aggregate query returned no version');
  }
  const parsed = Number(value);
  if (!Number.isSafeInteger(parsed) || parsed < 0) {
    throw new Error(`Invalid catalog aggregate version: ${String(value)}`);
  }
  return `txid:${String(value)}`;
};

@Injectable()
export class DocumentCatalogRepository {
  constructor(@InjectDataSource() private readonly dataSource: DataSource) {}

  async loadCorpusAggregate(): Promise<CatalogCorpusAggregate> {
    const rows = (await this.dataSource.query(RAW_CATALOG_SQL)) as RawCatalogRow[];
    const version = parseVersion(rows[0]?.catalog_version);
    const corpusRows: CatalogCorpusRow[] = rows
      .filter((row) => row.document_id !== null)
      .map((row) => ({
      document_id: row.document_id as string,
      file_name: row.file_name as string,
      doc_type: row.doc_type as string,
      doc_status: row.doc_status as DocumentCatalogStatus,
      created_at: row.created_at as Date | string,
      product_model:
        normalizeNullable(row.product_model) ?? uniqueValueOrNull(row.chunk_model),
      product_name: normalizeNullable(row.product_name ?? null),
      manufacturer:
        normalizeNullable(row.manufacturer) ?? uniqueValueOrNull(row.chunk_manufacturer),
      category: normalizeNullable(row.category) ?? uniqueValueOrNull(row.chunk_category),
      section_titles: normalizeValues(row.section_titles).sort((left, right) =>
        left.localeCompare(right),
      ),
      total_chunks: parseCount(row.total_chunks),
      indexed_chunks: parseCount(row.indexed_chunks),
    }));

    return { version, rows: corpusRows };
  }
}

export const RAW_CATALOG_SQL = `
  WITH catalog_version AS (
    SELECT
      pg_advisory_xact_lock(hashtext('smart-cs-document-catalog')),
      txid_current()::text AS version
  )
  SELECT
    catalog_version.version AS catalog_version,
    knowledge_documents.id AS document_id,
    knowledge_documents.file_name AS file_name,
    knowledge_documents.doc_type AS doc_type,
    knowledge_documents.status AS doc_status,
    knowledge_documents.created_at AS created_at,
    products.model_code AS product_model,
    products.name AS product_name,
    products.manufacturer AS manufacturer,
    products.category AS category,
    chunk_metadata.chunk_model AS chunk_model,
    chunk_metadata.chunk_manufacturer AS chunk_manufacturer,
    chunk_metadata.chunk_category AS chunk_category,
    COALESCE(chunk_counts.total_chunks, 0) AS total_chunks,
    COALESCE(chunk_counts.indexed_chunks, 0) AS indexed_chunks,
    COALESCE(chunk_metadata.section_titles, ARRAY[]::text[]) AS section_titles
  FROM catalog_version
  LEFT JOIN knowledge_documents
    ON TRUE
  LEFT JOIN products
    ON products.id = knowledge_documents.product_id
  LEFT JOIN (
    SELECT
      document_chunks.document_id,
      COUNT(document_chunks.id) AS total_chunks,
      COUNT(document_chunks.id) FILTER (WHERE document_chunks.embedding IS NOT NULL) AS indexed_chunks
    FROM document_chunks
    GROUP BY document_chunks.document_id
  ) AS chunk_counts
    ON chunk_counts.document_id = knowledge_documents.id
  LEFT JOIN (
    SELECT
      document_chunks.document_id,
      ARRAY_AGG(DISTINCT NULLIF(document_chunks.metadata->>'section_title', '') ORDER BY NULLIF(document_chunks.metadata->>'section_title', ''))
        FILTER (WHERE NULLIF(document_chunks.metadata->>'section_title', '') IS NOT NULL) AS section_titles,
      ARRAY_AGG(DISTINCT NULLIF(document_chunks.metadata->>'product_model', ''))
        FILTER (WHERE NULLIF(document_chunks.metadata->>'product_model', '') IS NOT NULL) AS chunk_model,
      ARRAY_AGG(DISTINCT NULLIF(document_chunks.metadata->>'manufacturer', ''))
        FILTER (WHERE NULLIF(document_chunks.metadata->>'manufacturer', '') IS NOT NULL) AS chunk_manufacturer,
      ARRAY_AGG(DISTINCT NULLIF(document_chunks.metadata->>'category', ''))
        FILTER (WHERE NULLIF(document_chunks.metadata->>'category', '') IS NOT NULL) AS chunk_category
    FROM document_chunks
    GROUP BY document_chunks.document_id
  ) AS chunk_metadata
    ON chunk_metadata.document_id = knowledge_documents.id
  ORDER BY knowledge_documents.created_at ASC, knowledge_documents.id ASC
`;
