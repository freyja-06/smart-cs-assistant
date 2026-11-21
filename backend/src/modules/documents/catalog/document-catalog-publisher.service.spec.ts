import { ConfigService } from '@nestjs/config';
import { describe, expect, it, vi } from 'vitest';
import { DocumentCatalogPublisher } from './document-catalog-publisher.service.js';
import type { DocumentCatalogSnapshot } from './document-catalog.types.js';

const snapshot: DocumentCatalogSnapshot = {
  version: 'txid:10',
  generated_at: '2026-11-22T00:00:00.000Z',
  total_documents: 1,
  retrieval_ready_count: 1,
  operational_counts: { pending: 0, processing: 0, failed: 0 },
  entries: [],
};

describe('DocumentCatalogPublisher', () => {
  it('retries transient failures and publishes with internal authentication', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response('temporary failure', { status: 503 }))
      .mockResolvedValueOnce(new Response('{}', { status: 200 }));
    const config = new ConfigService({
      AI_SERVICE_URL: 'http://ai-service:8000/',
      TICKET_DISPATCH_SECRET: 'dispatch-secret',
      DOCUMENT_CATALOG_HTTP_TIMEOUT_MS: 100,
      DOCUMENT_CATALOG_MAX_PAYLOAD_BYTES: 100_000,
      DOCUMENT_CATALOG_MAX_RETRIES: 2,
      DOCUMENT_CATALOG_RETRY_BACKOFF_MS: 0,
    });
    const publisher = new DocumentCatalogPublisher(config);

    await publisher.publish(snapshot);

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      'http://ai-service:8000/api/v1/internal/document-catalog',
    );
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({
      method: 'PUT',
      headers: {
        Authorization: 'Bearer dispatch-secret',
        'Content-Type': 'application/json',
      },
    });
  });

  it('does not retry permanent authentication failures', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(new Response('unauthorized', { status: 401 }));
    fetchMock.mockClear();
    const config = new ConfigService({
      AI_SERVICE_URL: 'http://ai-service:8000',
      TICKET_DISPATCH_SECRET: 'dispatch-secret',
      DOCUMENT_CATALOG_RETRY_BACKOFF_MS: 0,
    });
    const publisher = new DocumentCatalogPublisher(config);

    await expect(publisher.publish(snapshot)).rejects.toThrow(/401/);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
