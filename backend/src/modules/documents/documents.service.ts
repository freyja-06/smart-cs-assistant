import {
  Injectable,
  NotFoundException,
  BadRequestException,
  ConflictException,
  Logger,
  OnApplicationBootstrap,
  MessageEvent,
} from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { ConfigService } from '@nestjs/config';
import { FindOptionsWhere, In, IsNull, Repository } from 'typeorm';
import { Observable } from 'rxjs';
import * as fs from 'node:fs';
import { KnowledgeDocument } from '../../entities/knowledge-document.entity.js';
import { DocumentChunk } from '../../entities/document-chunk.entity.js';
import { Product } from '../../entities/product.entity.js';
import { DocumentStatus } from '../../entities/enums.js';
import { UploadDocumentDto } from './dto/upload-document.dto.js';
import {
  QueryDocumentDto,
  DocumentResponseDto,
  DocumentStatusDto,
} from './dto/document-response.dto.js';
import type { JwtUser } from '../auth/auth.types.js';
import { DocumentParserService } from './document-parser.service.js';
import { ChunkingService } from './chunking.service.js';

export const INTERRUPTED_BY_RESTART_MESSAGE =
  'Processing was interrupted by a server restart. Please upload the file again.';

const RAW_CHUNK_SAVE_BATCH_SIZE = 100;

@Injectable()
export class DocumentsService implements OnApplicationBootstrap {
  private readonly logger = new Logger(DocumentsService.name);

  constructor(
    @InjectRepository(KnowledgeDocument)
    private readonly documentRepository: Repository<KnowledgeDocument>,
    @InjectRepository(Product)
    private readonly productRepository: Repository<Product>,
    @InjectRepository(DocumentChunk)
    private readonly documentChunkRepository: Repository<DocumentChunk>,
    private readonly documentParserService: DocumentParserService,
    private readonly chunkingService: ChunkingService,
    private readonly configService: ConfigService,
  ) {}

  async onApplicationBootstrap(): Promise<void> {
    try {
      const result = await this.documentRepository.update(
        {
          status: In([DocumentStatus.PENDING, DocumentStatus.PROCESSING]),
        },
        {
          status: DocumentStatus.FAILED,
          errorMessage: INTERRUPTED_BY_RESTART_MESSAGE,
        },
      );
      if (result.affected && result.affected > 0) {
        this.logger.log(
          `Marked ${result.affected} interrupted document(s) as FAILED on startup`,
        );
      }
    } catch (error) {
      this.logger.error(
        `Failed to mark interrupted documents as FAILED on startup: ${error instanceof Error ? error.message : String(error)}`,
      );
    }

    try {
      await this.documentChunkRepository
        .createQueryBuilder()
        .delete()
        .where(
          'document_id IN (SELECT id FROM knowledge_documents WHERE status = :status)',
          { status: DocumentStatus.FAILED },
        )
        .execute();
    } catch (error) {
      this.logger.error(
        `Failed to clean up chunks of FAILED documents on startup: ${error instanceof Error ? error.message : String(error)}`,
      );
    }
  }

  async upload(
    file: Express.Multer.File,
    dto: UploadDocumentDto,
    user: JwtUser,
  ): Promise<DocumentResponseDto> {
    try {
      if (dto.productId) {
        const product = await this.productRepository.findOne({
          where: { id: dto.productId },
        });
        if (!product) {
          throw new BadRequestException('Product not found');
        }
      }

      const document = this.documentRepository.create({
        fileName: file.originalname,
        filePath: file.path,
        status: DocumentStatus.PENDING,
        progress: 0,
        uploadedById: user.id,
        productId: dto.productId ?? null,
        docType: dto.docType,
      });

      const saved = await this.documentRepository.save(document);
      void this.processDocumentAsync(saved.id).catch((err: unknown) => {
        this.logger.error(
          `Unexpected rejection in processDocumentAsync for ${saved.id}: ${err instanceof Error ? err.message : String(err)}`,
        );
      });
      return this.toResponseDto(saved);
    } catch (error) {
      if (file?.path) {
        try {
          await fs.promises.unlink(file.path);
        } catch {
          // ignore cleanup failure
        }
      }
      throw error;
    }
  }

  /**
   * Alias giữ tương thích với các test gọi trực tiếp service.processDocument(id)
   */
  async processDocument(id: string): Promise<void> {
    return this.processDocumentAsync(id);
  }

  /**
   * Luồng Ingestion tái cơ cấu:
   * 1. Parse PDF/DOCX -> Semantic Chunking
   * 2. Batch INSERT toàn bộ chunks thô (embedding = null) vào bảng document_chunks
   * 3. Cập nhật knowledge_documents.progress = 20
   * 4. Gửi POST /api/v1/ingest/trigger (payload metadata gọn nhẹ) sang AI Service
   * 5. Lắng nghe SSE stream từ AI Service để đồng bộ progress -> 100% completed
   */
  async processDocumentAsync(id: string): Promise<void> {
    let document: KnowledgeDocument | null = null;
    try {
      document = await this.documentRepository.findOne({ where: { id } });
      if (!document) {
        this.logger.error(`Document with ID ${id} not found for processing`);
        return;
      }

      let product: Product | null = null;
      if (document.productId) {
        product = await this.productRepository.findOne({
          where: { id: document.productId },
        });
      }

      // Bước 1: Đánh dấu đang xử lý cấu trúc tài liệu (progress = 10)
      document.status = DocumentStatus.PROCESSING;
      document.progress = 10;
      await this.documentRepository.save({ ...document });

      // Bước 2: Parse file và chia nhỏ thành các chunks có cấu trúc
      const pages = await this.documentParserService.parse(document.filePath);
      const chunks = this.chunkingService.chunk(pages, {
        productModel: product?.modelCode ?? null,
        category: product?.category ?? null,
        docType: document.docType,
        fileName: document.fileName,
      });

      if (!chunks || chunks.length === 0) {
        throw new Error('Document contains no text');
      }

      // Bước 3: Lưu toàn bộ chunk thô vào document_chunks với embedding = null
      const chunkEntities = chunks.map((c) =>
        this.documentChunkRepository.create({
          documentId: document!.id,
          chunkIndex: c.chunkIndex,
          content: c.content,
          embedding: null,
          metadata: { ...c.metadata },
        }),
      );

      for (let i = 0; i < chunkEntities.length; i += RAW_CHUNK_SAVE_BATCH_SIZE) {
        const batch = chunkEntities.slice(i, i + RAW_CHUNK_SAVE_BATCH_SIZE);
        await this.documentChunkRepository.save(batch);
      }

      // Bước 4: Cập nhật tiến độ lên 20% sau khi lưu xong chunks thô
      document.progress = 20;
      await this.documentRepository.save({ ...document });

      // Bước 5: Gửi HTTP POST /api/v1/ingest/trigger sang AI Service
      const baseUrl = this.getAiServiceBaseUrl();
      const timeoutMs =
        Number(
          this.configService.get<string | number>('AI_INGEST_TIMEOUT_MS'),
        ) || 300000;
      const triggerUrl = `${baseUrl}/api/v1/ingest/trigger`;

      const triggerPayload = {
        document_id: document.id,
        total_chunks: chunks.length,
        metadata: {
          product_model: product?.modelCode ?? null,
          category: product?.category ? String(product.category) : null,
          doc_type: String(document.docType).toLowerCase(),
          file_name: document.fileName,
        },
      };

      const response = await fetch(triggerUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(triggerPayload),
        signal: AbortSignal.timeout(timeoutMs),
      });

      if (!response.ok) {
        let bodyExcerpt = '';
        try {
          bodyExcerpt = (await response.text()).trim();
        } catch {
          bodyExcerpt = response.statusText;
        }
        const excerpt = bodyExcerpt || response.statusText || 'Unknown error';
        throw new Error(
          `ai-service ingest trigger failed (${response.status}): ${excerpt}`,
        );
      }

      // Bước 6: Lắng nghe SSE stream từ AI Service để đồng bộ tiến trình vào DB
      await this.consumeAiProgressStream(document, timeoutMs);
    } catch (error) {
      const rawMessage = error instanceof Error ? error.message : String(error);
      const errorMessage = rawMessage.slice(0, 500);

      if (document) {
        try {
          document.status = DocumentStatus.FAILED;
          document.errorMessage = errorMessage;
          await this.documentRepository.save({ ...document });
        } catch (saveError) {
          this.logger.error(
            `Failed to save document error state for ${id}: ${saveError instanceof Error ? saveError.message : String(saveError)}`,
          );
        }

        try {
          await this.documentChunkRepository.delete({ documentId: document.id });
        } catch (chunkError) {
          this.logger.error(
            `Failed to clean up chunks for failed document ${document.id}: ${chunkError instanceof Error ? chunkError.message : String(chunkError)}`,
          );
        }
      } else {
        this.logger.error(`Error processing document ${id}: ${errorMessage}`);
      }
    }
  }

  /**
   * Quyết định trạng thái hoàn tất từ database:
   * Nếu có chunk và tất cả đã có embedding -> COMPLETED.
   * Ngược lại -> throw Error(reason) để catch block chuyển sang FAILED và dọn dẹp chunk.
   */
  private async finishFromChunkState(
    document: KnowledgeDocument,
    reason: string,
  ): Promise<void> {
    const totalChunks = await this.documentChunkRepository.count({
      where: { documentId: document.id },
    });
    const missingEmbeddingCount = await this.documentChunkRepository.count({
      where: { documentId: document.id, embedding: IsNull() },
    });

    if (totalChunks > 0 && missingEmbeddingCount === 0) {
      document.status = DocumentStatus.COMPLETED;
      document.progress = 100;
      document.errorMessage = null;
      await this.documentRepository.save({ ...document });
      return;
    }

    throw new Error(reason);
  }

  /**
   * Lắng nghe SSE stream từ AI Service ở tầng Backend để tự động cập nhật
   * knowledge_documents.progress và status = 'completed' / 'failed'.
   */
  private async consumeAiProgressStream(
    document: KnowledgeDocument,
    timeoutMs: number,
  ): Promise<void> {
    const baseUrl = this.getAiServiceBaseUrl();
    const streamUrl = `${baseUrl}/api/v1/ingest/stream/${encodeURIComponent(document.id)}`;

    let streamResp: Response;
    try {
      streamResp = await fetch(streamUrl, {
        method: 'GET',
        headers: { Accept: 'text/event-stream' },
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch (error) {
      const originalMessage =
        error instanceof Error ? error.message : String(error);
      await this.finishFromChunkState(
        document,
        `Lost connection to ai-service progress stream: ${originalMessage}`,
      );
      return;
    }

    if (!streamResp.ok || !streamResp.body) {
      await this.finishFromChunkState(
        document,
        `ai-service progress stream unavailable (${streamResp.status})`,
      );
      return;
    }

    for await (const sseEvent of this.parseSseStream(streamResp.body)) {
      if (sseEvent.event === 'progress') {
        const nextProgress = Number(sseEvent.data?.progress ?? document.progress);
        if (Number.isFinite(nextProgress) && nextProgress > document.progress) {
          document.progress = Math.min(99, nextProgress);
          await this.documentRepository.save({ ...document });
        }
      } else if (sseEvent.event === 'completed') {
        document.status = DocumentStatus.COMPLETED;
        document.progress = 100;
        document.errorMessage = null;
        await this.documentRepository.save({ ...document });
        return;
      } else if (sseEvent.event === 'error') {
        const errMsg = String(
          sseEvent.data?.error || 'AI Service embedding failed',
        );
        throw new Error(errMsg);
      }
    }

    await this.finishFromChunkState(
      document,
      'ai-service progress stream ended before ingestion completed',
    );
  }

  /**
   * SSE Proxy phục vụ GET /api/v1/documents/:id/progress-stream cho Frontend.
   */
  streamDocumentProgress(id: string): Observable<MessageEvent> {
    return new Observable<MessageEvent>((subscriber) => {
      const abortController = new AbortController();

      void (async () => {
        try {
          const doc = await this.documentRepository.findOne({ where: { id } });
          if (!doc) {
            subscriber.next({
              type: 'error',
              data: {
                document_id: id,
                status: DocumentStatus.FAILED,
                error: `Document with ID ${id} not found`,
                progress: 0,
              },
            });
            subscriber.complete();
            return;
          }

          // Nếu tài liệu đã hoàn tất hoặc thất bại từ trước, trả ngay trạng thái cuối
          if (doc.status === DocumentStatus.COMPLETED) {
            subscriber.next({
              type: 'completed',
              data: {
                document_id: doc.id,
                total_indexed: 0,
                status: DocumentStatus.COMPLETED,
                progress: 100,
              },
            });
            subscriber.complete();
            return;
          }

          if (doc.status === DocumentStatus.FAILED) {
            subscriber.next({
              type: 'error',
              data: {
                document_id: doc.id,
                status: DocumentStatus.FAILED,
                error: doc.errorMessage || 'Document processing failed',
                progress: doc.progress,
              },
            });
            subscriber.complete();
            return;
          }

          // Phát sự kiện khởi tạo hiện tại từ DB
          subscriber.next({
            type: 'started',
            data: {
              document_id: doc.id,
              status: doc.status,
              progress: doc.progress,
            },
          });

          const baseUrl = this.getAiServiceBaseUrl();
          const streamUrl = `${baseUrl}/api/v1/ingest/stream/${encodeURIComponent(id)}`;
          const response = await fetch(streamUrl, {
            method: 'GET',
            headers: { Accept: 'text/event-stream' },
            signal: abortController.signal,
          });

          if (!response.ok || !response.body) {
            throw new Error(
              `Upstream SSE stream unavailable (${response.status})`,
            );
          }

          for await (const sseEvent of this.parseSseStream(response.body)) {
            if (abortController.signal.aborted) break;

            if (sseEvent.event === 'completed') {
              await this.documentRepository.update(
                { id: doc.id },
                {
                  status: DocumentStatus.COMPLETED,
                  progress: 100,
                  errorMessage: null,
                },
              );
            } else if (sseEvent.event === 'error') {
              const errText = String(
                sseEvent.data?.error || 'Embedding provider error',
              ).slice(0, 500);
              await this.documentRepository.update(
                { id: doc.id },
                {
                  status: DocumentStatus.FAILED,
                  errorMessage: errText,
                },
              );
            } else if (
              sseEvent.event === 'progress' &&
              typeof sseEvent.data?.progress === 'number'
            ) {
              await this.documentRepository.update(
                { id: doc.id },
                { progress: Math.min(99, sseEvent.data.progress) },
              );
            }

            subscriber.next({
              type: sseEvent.event,
              data: sseEvent.data,
            });

            if (
              sseEvent.event === 'completed' ||
              sseEvent.event === 'error'
            ) {
              break;
            }
          }
          subscriber.complete();
        } catch (err) {
          if (!abortController.signal.aborted) {
            subscriber.next({
              type: 'error',
              data: {
                document_id: id,
                status: DocumentStatus.FAILED,
                error: err instanceof Error ? err.message : String(err),
                progress: 0,
              },
            });
            subscriber.complete();
          }
        }
      })();

      return () => {
        abortController.abort();
      };
    });
  }

  private async *parseSseStream(
    body: any,
  ): AsyncGenerator<{ event: string; data: Record<string, any> }> {
    if (typeof body.getReader === 'function') {
      const reader = body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      try {
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          buffer = buffer.replace(/\r\n/g, '\n');

          let boundary = buffer.indexOf('\n\n');
          while (boundary !== -1) {
            const rawFrame = buffer.slice(0, boundary).trim();
            buffer = buffer.slice(boundary + 2);
            boundary = buffer.indexOf('\n\n');

            if (!rawFrame) continue;

            let eventName = 'message';
            const dataLines: string[] = [];

            for (const line of rawFrame.split('\n')) {
              if (line.startsWith('event:')) {
                eventName = line.slice(6).trim();
              } else if (line.startsWith('data:')) {
                dataLines.push(line.slice(5).trim());
              }
            }

            if (dataLines.length > 0) {
              const rawData = dataLines.join('\n');
              try {
                const parsed = JSON.parse(rawData) as Record<string, any>;
                yield { event: eventName, data: parsed };
              } catch {
                yield { event: eventName, data: { message: rawData } };
              }
            }
          }
        }
      } finally {
        reader.releaseLock();
      }
    } else if (typeof body[Symbol.asyncIterator] === 'function') {
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      for await (const chunk of body) {
        const text =
          typeof chunk === 'string'
            ? chunk
            : decoder.decode(chunk, { stream: true });
        buffer += text.replace(/\r\n/g, '\n');

        let boundary = buffer.indexOf('\n\n');
        while (boundary !== -1) {
          const rawFrame = buffer.slice(0, boundary).trim();
          buffer = buffer.slice(boundary + 2);
          boundary = buffer.indexOf('\n\n');

          if (!rawFrame) continue;

          let eventName = 'message';
          const dataLines: string[] = [];

          for (const line of rawFrame.split('\n')) {
            if (line.startsWith('event:')) {
              eventName = line.slice(6).trim();
            } else if (line.startsWith('data:')) {
              dataLines.push(line.slice(5).trim());
            }
          }

          if (dataLines.length > 0) {
            const rawData = dataLines.join('\n');
            try {
              const parsed = JSON.parse(rawData) as Record<string, any>;
              yield { event: eventName, data: parsed };
            } catch {
              yield { event: eventName, data: { message: rawData } };
            }
          }
        }
      }
    }
  }

  private getAiServiceBaseUrl(): string {
    return (
      this.configService.get<string>('AI_SERVICE_URL') ||
      'http://localhost:8000'
    ).replace(/\/+$/, '');
  }

  async findAll(
    query?: QueryDocumentDto,
  ): Promise<{ data: DocumentResponseDto[]; total: number }> {
    const where: FindOptionsWhere<KnowledgeDocument> = {};
    if (query?.productId) {
      where.productId = query.productId;
    }
    if (query?.docType) {
      where.docType = query.docType;
    }
    if (query?.status) {
      where.status = query.status;
    }

    const [data, total] = await this.documentRepository.findAndCount({
      where,
      order: { createdAt: 'DESC' },
    });

    return {
      data: data.map((doc) => this.toResponseDto(doc)),
      total,
    };
  }

  async remove(id: string): Promise<void> {
    const document = await this.documentRepository.findOne({
      where: { id },
    });
    if (!document) {
      throw new NotFoundException(`Document with ID ${id} not found`);
    }

    if (
      document.status === DocumentStatus.PENDING ||
      document.status === DocumentStatus.PROCESSING
    ) {
      throw new ConflictException(
        'Document is still being processed. Try again when it has completed or failed.',
      );
    }

    await this.documentRepository.manager.transaction(
      async (transactionalEntityManager) => {
        await transactionalEntityManager.delete(DocumentChunk, {
          documentId: id,
        });
        await transactionalEntityManager.delete(KnowledgeDocument, { id });
      },
    );

    if (document.filePath) {
      try {
        await fs.promises.unlink(document.filePath);
      } catch (error) {
        this.logger.warn(
          `Failed to delete file ${document.filePath} for document ${id}: ${error instanceof Error ? error.message : String(error)}`,
        );
      }
    }
  }

  async getStatus(id: string): Promise<DocumentStatusDto> {
    const document = await this.documentRepository.findOne({
      where: { id },
    });
    if (!document) {
      throw new NotFoundException(`Document with ID ${id} not found`);
    }

    return this.toStatusDto(document);
  }

  private toResponseDto(doc: KnowledgeDocument): DocumentResponseDto {
    return {
      id: doc.id,
      fileName: doc.fileName,
      docType: doc.docType,
      productId: doc.productId ?? null,
      status: doc.status,
      progress: doc.progress,
      errorMessage: doc.errorMessage ?? null,
      uploadedById: doc.uploadedById,
      createdAt: doc.createdAt,
      updatedAt: doc.updatedAt,
    };
  }

  private toStatusDto(doc: KnowledgeDocument): DocumentStatusDto {
    return {
      id: doc.id,
      status: doc.status,
      progress: doc.progress,
      errorMessage: doc.errorMessage ?? null,
    };
  }
}
