import { Injectable, Logger } from '@nestjs/common';
import { DocumentCatalogPublisher } from './document-catalog-publisher.service.js';
import { DocumentCatalogService } from './document-catalog.service.js';
import type {
  CatalogRefreshStatus,
  DocumentCatalogSnapshot,
} from './document-catalog.types.js';

@Injectable()
export class DocumentCatalogRefreshService {
  private readonly logger = new Logger(DocumentCatalogRefreshService.name);
  private scheduled = false;
  private running = false;
  private pending = false;
  private pendingReason: string | null = null;
  private lastSuccessfulSnapshot: DocumentCatalogSnapshot | null = null;
  private status: CatalogRefreshStatus = {
    state: 'idle',
    version: null,
    generated_at: null,
    total_documents: null,
    retrieval_ready_count: null,
    retry_attempt: 0,
    last_error_class: null,
    last_reason: null,
  };

  constructor(
    private readonly catalogService: DocumentCatalogService,
    private readonly publisher: DocumentCatalogPublisher,
  ) {}

  requestRefresh(reason: string): void {
    this.pending = true;
    this.pendingReason = reason;
    if (this.running || this.scheduled) return;

    this.scheduled = true;
    this.status = { ...this.status, state: 'scheduled', last_reason: reason };
    setTimeout(() => {
      this.scheduled = false;
      void this.drain().catch((error: unknown) => {
        this.logger.error(
          `Unhandled catalog refresh rejection: ${error instanceof Error ? error.message : String(error)}`,
        );
      });
    }, 0);
  }

  async refreshNow(): Promise<CatalogRefreshStatus> {
    this.pending = false;
    this.pendingReason = 'manual';
    await this.executeOnce();
    return this.getRefreshStatus();
  }

  getRefreshStatus(): CatalogRefreshStatus {
    return { ...this.status };
  }

  getLastSuccessfulSnapshot(): DocumentCatalogSnapshot | null {
    return this.lastSuccessfulSnapshot;
  }

  async publishSnapshot(snapshot: DocumentCatalogSnapshot): Promise<void> {
    await this.publisher.publish(snapshot);
  }

  private async drain(): Promise<void> {
    if (this.running) return;
    this.running = true;
    try {
      while (this.pending) {
        this.pending = false;
        await this.executeOnce();
      }
    } finally {
      this.running = false;
    }
  }

  private async executeOnce(): Promise<void> {
    const reason = this.pendingReason;
    this.pendingReason = null;
    this.status = { ...this.status, state: 'running', last_reason: reason };

    try {
      const snapshot = await this.catalogService.buildSnapshot();
      await this.publishSnapshot(snapshot);
      this.lastSuccessfulSnapshot = snapshot;
      this.status = {
        state: 'succeeded',
        version: snapshot.version,
        generated_at: snapshot.generated_at,
        total_documents: snapshot.total_documents,
        retrieval_ready_count: snapshot.retrieval_ready_count,
        retry_attempt: 0,
        last_error_class: null,
        last_reason: reason,
      };
    } catch (error) {
      this.status = {
        ...this.status,
        state: 'failed',
        last_error_class: error instanceof Error ? error.constructor.name : 'UnknownError',
        last_reason: reason,
      };
      this.logger.error(
        `Catalog refresh failed (${reason ?? 'unknown'}): ${error instanceof Error ? error.message : String(error)}`,
      );
    }
  }
}
