import {
  Injectable,
  NotFoundException,
  BadRequestException,
  Logger,
  OnApplicationBootstrap,
} from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { ConfigService } from '@nestjs/config';
import { FindOptionsWhere, In, Repository } from 'typeorm';
import * as fs from 'node:fs';
import { KnowledgeDocument } from '../../entities/knowledge-document.entity.js';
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

@Injectable()
export class DocumentsService implements OnApplicationBootstrap {
  private readonly logger = new Logger(DocumentsService.name);

  constructor(
    @InjectRepository(KnowledgeDocument)
    private readonly documentRepository: Repository<KnowledgeDocument>,
    @InjectRepository(Product)
    private readonly productRepository: Repository<Product>,
    private readonly documentParserService: DocumentParserService,
    private readonly chunkingService: ChunkingService,
    private readonly configService: ConfigService,
  ) {}

  async onApplicationBootstrap(): Promise<void> {
    try {
      // Safe because processing only runs in-process: at boot nothing can legitimately be in progress (single backend instance).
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
      void this.processDocument(saved.id).catch((err: unknown) => {
        this.logger.error(
          `Unexpected rejection in processDocument for ${saved.id}: ${err instanceof Error ? err.message : String(err)}`,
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

  async processDocument(id: string): Promise<void> {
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

      document.status = DocumentStatus.PROCESSING;
      document.progress = 10;
      await this.documentRepository.save({ ...document });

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

      document.progress = 50;
      await this.documentRepository.save({ ...document });

      const baseUrl = (
        this.configService.get<string>('AI_SERVICE_URL') ||
        'http://localhost:8000'
      ).replace(/\/+$/, '');
      const timeoutMs =
        Number(
          this.configService.get<string | number>('AI_INGEST_TIMEOUT_MS'),
        ) || 300000;
      const ingestUrl = `${baseUrl}/api/v1/ingest`;

      const payload = {
        document_id: document.id,
        chunks: chunks.map((c) => ({
          chunk_index: c.chunkIndex,
          content: c.content,
          metadata: c.metadata,
        })),
      };

      const response = await fetch(ingestUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(payload),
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
          `ai-service ingest failed (${response.status}): ${excerpt}`,
        );
      }

      document.status = DocumentStatus.COMPLETED;
      document.progress = 100;
      document.errorMessage = null;
      await this.documentRepository.save({ ...document });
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
      } else {
        this.logger.error(`Error processing document ${id}: ${errorMessage}`);
      }
    }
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

    const [data, total] = await this.documentRepository.findAndCount({
      where,
      order: { createdAt: 'DESC' },
    });

    return {
      data: data.map((doc) => this.toResponseDto(doc)),
      total,
    };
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
