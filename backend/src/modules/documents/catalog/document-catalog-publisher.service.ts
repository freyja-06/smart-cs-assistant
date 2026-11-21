import { Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import type {
  CatalogSnapshotPublisher,
  DocumentCatalogSnapshot,
} from './document-catalog.types.js';

const DEFAULT_TIMEOUT_MS = 7_000;
const DEFAULT_MAX_PAYLOAD_BYTES = 2_000_000;
const DEFAULT_MAX_RETRIES = 3;
const DEFAULT_BACKOFF_MS = 250;

const configNumber = (
  config: ConfigService,
  key: string,
  fallback: number,
  minimum: number,
): number => {
  const value = Number(config.get<string | number>(key));
  return Number.isFinite(value) && value >= minimum ? value : fallback;
};

const isTransientStatus = (status: number): boolean =>
  status === 408 || status === 429 || status >= 500;

@Injectable()
export class DocumentCatalogPublisher implements CatalogSnapshotPublisher {
  constructor(private readonly config: ConfigService) {}

  async publish(snapshot: DocumentCatalogSnapshot): Promise<void> {
    const baseUrl = this.config.get<string>('AI_SERVICE_URL') || 'http://localhost:8000';
    const secret = this.config.get<string>('TICKET_DISPATCH_SECRET');
    if (!secret) throw new Error('Document catalog publisher secret is not configured');

    let url: URL;
    try {
      url = new URL(baseUrl);
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) {
        throw new Error('Invalid AI service URL');
      }
      url.pathname = `${url.pathname.replace(/\/+$/, '')}/api/v1/internal/document-catalog`;
      url.search = '';
      url.hash = '';
    } catch {
      throw new Error('Invalid AI service URL');
    }

    const body = JSON.stringify(snapshot);
    const maxPayloadBytes = configNumber(
      this.config,
      'DOCUMENT_CATALOG_MAX_PAYLOAD_BYTES',
      DEFAULT_MAX_PAYLOAD_BYTES,
      1,
    );
    if (new TextEncoder().encode(body).byteLength > maxPayloadBytes) {
      throw new Error('Document catalog payload exceeds configured size limit');
    }

    const timeoutMs = configNumber(
      this.config,
      'DOCUMENT_CATALOG_HTTP_TIMEOUT_MS',
      DEFAULT_TIMEOUT_MS,
      1,
    );
    const maxRetries = configNumber(
      this.config,
      'DOCUMENT_CATALOG_MAX_RETRIES',
      DEFAULT_MAX_RETRIES,
      0,
    );
    const backoffMs = configNumber(
      this.config,
      'DOCUMENT_CATALOG_RETRY_BACKOFF_MS',
      DEFAULT_BACKOFF_MS,
      0,
    );

    for (let attempt = 0; attempt <= maxRetries; attempt += 1) {
      let response: Response;
      try {
        response = await fetch(url.href, {
          method: 'PUT',
          redirect: 'error',
          signal: AbortSignal.timeout(timeoutMs),
          headers: {
            Authorization: `Bearer ${secret}`,
            'Content-Type': 'application/json',
          },
          body,
        });
      } catch (error) {
        const canRetry =
          error instanceof TypeError ||
          (error instanceof DOMException && error.name === 'TimeoutError');
        if (!canRetry || attempt >= maxRetries) throw error;
        response = undefined as never;
      }

      if (response?.ok) return;
      if (response && (!isTransientStatus(response.status) || attempt >= maxRetries)) {
        throw new Error(`Document catalog publication failed (${response.status})`);
      }

      const delay = backoffMs * 2 ** attempt;
      if (delay > 0) await new Promise((resolve) => setTimeout(resolve, delay));
    }
  }
}
