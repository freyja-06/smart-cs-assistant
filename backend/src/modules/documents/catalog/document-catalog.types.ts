export type DocumentCatalogStatus = 'pending' | 'processing' | 'completed' | 'failed';

export interface DocumentCatalogEntry {
  document_id: string;
  file_name: string;
  normalized_file_name: string;
  doc_type: string;
  manufacturer: string | null;
  brand: string | null;
  product_model: string | null;
  product_name?: string | null;
  category: string | null;
  section_titles: string[];
  total_chunks: number;
  indexed_chunks: number;
  status: DocumentCatalogStatus;
  retrieval_ready: boolean;
}

export interface CatalogOperationalCounts {
  pending: number;
  processing: number;
  failed: number;
}

export interface DocumentCatalogSnapshot {
  version: string;
  generated_at: string;
  total_documents: number;
  retrieval_ready_count: number;
  operational_counts: CatalogOperationalCounts;
  entries: DocumentCatalogEntry[];
}

export interface CatalogSnapshotPublisher {
  publish(snapshot: DocumentCatalogSnapshot): Promise<void>;
}

export type CatalogRefreshState = 'idle' | 'scheduled' | 'running' | 'succeeded' | 'failed';

export interface CatalogRefreshStatus {
  state: CatalogRefreshState;
  version: string | null;
  generated_at: string | null;
  total_documents: number | null;
  retrieval_ready_count: number | null;
  retry_attempt: number;
  last_error_class: string | null;
  last_reason: string | null;
}

export interface CatalogCorpusAggregate {
  version: string;
  rows: CatalogCorpusRow[];
}

export interface CatalogCorpusRow {
  document_id: string;
  file_name: string;
  doc_type: string;
  doc_status: DocumentCatalogStatus;
  created_at: Date | string;
  product_model: string | null;
  product_name?: string | null;
  manufacturer: string | null;
  category: string | null;
  section_titles: string[];
  total_chunks: number;
  indexed_chunks: number;
}

export interface CatalogCorpusAggregateResult {
  version: string;
  rows: CatalogCorpusRow[];
}
