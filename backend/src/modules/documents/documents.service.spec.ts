import { describe, it, expect, beforeEach, vi, afterEach } from 'vitest';
import { Test, TestingModule } from '@nestjs/testing';
import { getRepositoryToken } from '@nestjs/typeorm';
import { In } from 'typeorm';
import { BadRequestException, NotFoundException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import * as fs from 'node:fs';
import {
  DocumentsService,
  INTERRUPTED_BY_RESTART_MESSAGE,
} from './documents.service.js';
import { DocumentParserService } from './document-parser.service.js';
import { ChunkingService } from './chunking.service.js';
import { KnowledgeDocument } from '../../entities/knowledge-document.entity.js';
import { DocumentChunk } from '../../entities/document-chunk.entity.js';
import { Product } from '../../entities/product.entity.js';
import {
  DocType,
  DocumentStatus,
  ProductCategory,
  UserRole,
} from '../../entities/enums.js';
import type { JwtUser } from '../auth/auth.types.js';

describe('DocumentsService', () => {
  let service: DocumentsService;
  let mockDocumentRepository: {
    create: ReturnType<typeof vi.fn>;
    save: ReturnType<typeof vi.fn>;
    findOne: ReturnType<typeof vi.fn>;
    findAndCount: ReturnType<typeof vi.fn>;
    update: ReturnType<typeof vi.fn>;
  };
  let mockProductRepository: {
    findOne: ReturnType<typeof vi.fn>;
  };
  let mockDocumentChunkRepository: {
    create: ReturnType<typeof vi.fn>;
    save: ReturnType<typeof vi.fn>;
  };
  let mockDocumentParserService: {
    parse: ReturnType<typeof vi.fn>;
  };
  let mockChunkingService: {
    chunk: ReturnType<typeof vi.fn>;
  };
  let mockConfigService: {
    get: ReturnType<typeof vi.fn>;
  };

  const sampleUser: JwtUser = {
    id: 'user-admin-uuid',
    email: 'admin@smartcs.com',
    role: UserRole.ADMIN,
  };

  const sampleFile = {
    originalname: 'user-guide.pdf',
    path: 'uploads/mock-uuid-1234.pdf',
    mimetype: 'application/pdf',
    size: 2048,
  } as Express.Multer.File;

  beforeEach(async () => {
    mockDocumentRepository = {
      create: vi.fn((entity) => ({
        id: 'doc-uuid-5678',
        createdAt: new Date('2026-11-03T12:00:00Z'),
        updatedAt: new Date('2026-11-03T12:00:00Z'),
        errorMessage: null,
        ...entity,
      })),
      save: vi.fn((entity) =>
        Promise.resolve({
          id: 'doc-uuid-5678',
          createdAt: new Date('2026-11-03T12:00:00Z'),
          updatedAt: new Date('2026-11-03T12:00:00Z'),
          errorMessage: null,
          ...entity,
        }),
      ),
      findOne: vi.fn(),
      findAndCount: vi.fn(),
      update: vi.fn(),
    };

    mockProductRepository = {
      findOne: vi.fn(),
    };

    mockDocumentChunkRepository = {
      create: vi.fn((entity) => ({
        id: 'chunk-uuid-1',
        createdAt: new Date('2026-11-03T12:00:00Z'),
        ...entity,
      })),
      save: vi.fn((entities) => Promise.resolve(entities)),
    };

    mockDocumentParserService = {
      parse: vi
        .fn()
        .mockResolvedValue([{ pageNumber: 1, text: 'Sample parsed text' }]),
    };

    mockChunkingService = {
      chunk: vi.fn().mockReturnValue([
        {
          chunkIndex: 0,
          content: 'Sample chunk 1',
          metadata: {
            product_model: 'WM-100',
            category: 'WASHING_MACHINE',
            doc_type: 'MANUAL',
            page_number: 1,
            file_name: 'user-guide.pdf',
            section_title: 'Introduction',
          },
        },
      ]),
    };

    mockConfigService = {
      get: vi.fn((key: string) => {
        if (key === 'AI_SERVICE_URL') return 'http://mock-ai:8000';
        if (key === 'AI_INGEST_TIMEOUT_MS') return 300000;
        return null;
      }),
    };

    const module: TestingModule = await Test.createTestingModule({
      providers: [
        DocumentsService,
        {
          provide: getRepositoryToken(KnowledgeDocument),
          useValue: mockDocumentRepository,
        },
        {
          provide: getRepositoryToken(Product),
          useValue: mockProductRepository,
        },
        {
          provide: getRepositoryToken(DocumentChunk),
          useValue: mockDocumentChunkRepository,
        },
        {
          provide: DocumentParserService,
          useValue: mockDocumentParserService,
        },
        {
          provide: ChunkingService,
          useValue: mockChunkingService,
        },
        {
          provide: ConfigService,
          useValue: mockConfigService,
        },
      ],
    }).compile();

    service = module.get<DocumentsService>(DocumentsService);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  describe('upload', () => {
    it('creates a pending, progress 0 record owned by the uploader, and returns no filePath', async () => {
      mockProductRepository.findOne.mockResolvedValue({
        id: 'product-uuid-1',
        name: 'Smart Washing Machine',
      });

      const result = await service.upload(
        sampleFile,
        {
          docType: DocType.MANUAL,
          productId: 'product-uuid-1',
        },
        sampleUser,
      );

      expect(mockDocumentRepository.create).toHaveBeenCalledWith({
        fileName: 'user-guide.pdf',
        filePath: 'uploads/mock-uuid-1234.pdf',
        status: DocumentStatus.PENDING,
        progress: 0,
        uploadedById: sampleUser.id,
        productId: 'product-uuid-1',
        docType: DocType.MANUAL,
      });
      expect(mockDocumentRepository.save).toHaveBeenCalled();

      expect(result.id).toBe('doc-uuid-5678');
      expect(result.fileName).toBe('user-guide.pdf');
      expect(result.docType).toBe(DocType.MANUAL);
      expect(result.productId).toBe('product-uuid-1');
      expect(result.status).toBe(DocumentStatus.PENDING);
      expect(result.progress).toBe(0);
      expect(result.uploadedById).toBe(sampleUser.id);
      expect((result as Record<string, unknown>).filePath).toBeUndefined();
    });

    it('returns the pending record without waiting for processing, and triggers processDocument', async () => {
      mockProductRepository.findOne.mockResolvedValue({
        id: 'product-uuid-1',
        name: 'Smart Washing Machine',
      });
      const processDocSpy = vi
        .spyOn(service, 'processDocumentAsync')
        .mockImplementation(() => new Promise(() => {}));

      const result = await service.upload(
        sampleFile,
        {
          docType: DocType.MANUAL,
          productId: 'product-uuid-1',
        },
        sampleUser,
      );

      expect(result.status).toBe(DocumentStatus.PENDING);
      expect(result.progress).toBe(0);
      expect(result.id).toBe('doc-uuid-5678');
      expect(processDocSpy).toHaveBeenCalledWith('doc-uuid-5678');
    });

    it('unknown productId throws BadRequestException (400) and stored file is removed', async () => {
      const unlinkSpy = vi
        .spyOn(fs.promises, 'unlink')
        .mockResolvedValue(undefined);
      mockProductRepository.findOne.mockResolvedValue(null);

      await expect(
        service.upload(
          sampleFile,
          {
            docType: DocType.MANUAL,
            productId: 'unknown-product-uuid',
          },
          sampleUser,
        ),
      ).rejects.toThrow(new BadRequestException('Product not found'));

      expect(unlinkSpy).toHaveBeenCalledWith('uploads/mock-uuid-1234.pdf');
      expect(mockDocumentRepository.save).not.toHaveBeenCalled();
    });

    it('removes stored file and rethrows if database save fails', async () => {
      const unlinkSpy = vi
        .spyOn(fs.promises, 'unlink')
        .mockResolvedValue(undefined);
      mockDocumentRepository.save.mockRejectedValue(
        new Error('Database error during save'),
      );

      await expect(
        service.upload(
          sampleFile,
          {
            docType: DocType.FAQ,
          },
          sampleUser,
        ),
      ).rejects.toThrow('Database error during save');

      expect(unlinkSpy).toHaveBeenCalledWith('uploads/mock-uuid-1234.pdf');
    });
  });

  describe('findAll', () => {
    it('passes the productId and docType filters through and returns { data, total } without filePath', async () => {
      const mockDoc = {
        id: 'doc-uuid-1',
        fileName: 'spec.pdf',
        filePath: 'uploads/secret-stored-path.pdf',
        docType: DocType.CATALOG,
        productId: 'product-uuid-1',
        status: DocumentStatus.PENDING,
        progress: 0,
        errorMessage: null,
        uploadedById: sampleUser.id,
        createdAt: new Date('2026-11-03T10:00:00Z'),
        updatedAt: new Date('2026-11-03T10:00:00Z'),
      };
      mockDocumentRepository.findAndCount.mockResolvedValue([[mockDoc], 1]);

      const result = await service.findAll({
        productId: 'product-uuid-1',
        docType: DocType.CATALOG,
      });

      expect(mockDocumentRepository.findAndCount).toHaveBeenCalledWith({
        where: {
          productId: 'product-uuid-1',
          docType: DocType.CATALOG,
        },
        order: { createdAt: 'DESC' },
      });
      expect(result.total).toBe(1);
      expect(result.data).toHaveLength(1);
      expect(result.data[0].id).toBe('doc-uuid-1');
      expect(
        (result.data[0] as Record<string, unknown>).filePath,
      ).toBeUndefined();
    });

    it('returns all documents newest first when no filters are provided', async () => {
      mockDocumentRepository.findAndCount.mockResolvedValue([[], 0]);

      const result = await service.findAll();

      expect(mockDocumentRepository.findAndCount).toHaveBeenCalledWith({
        where: {},
        order: { createdAt: 'DESC' },
      });
      expect(result).toEqual({ data: [], total: 0 });
    });
  });

  describe('getStatus', () => {
    it('throws NotFoundException (404) when document id does not exist', async () => {
      mockDocumentRepository.findOne.mockResolvedValue(null);

      await expect(service.getStatus('missing-uuid')).rejects.toThrow(
        NotFoundException,
      );
    });

    it('returns existing document status with only { id, status, progress, errorMessage }', async () => {
      mockDocumentRepository.findOne.mockResolvedValue({
        id: 'doc-uuid-999',
        fileName: 'full-document.pdf',
        filePath: 'uploads/full-document.pdf',
        docType: DocType.MANUAL,
        productId: 'product-1',
        status: DocumentStatus.PROCESSING,
        progress: 45,
        errorMessage: null,
        uploadedById: sampleUser.id,
        createdAt: new Date(),
        updatedAt: new Date(),
      });

      const status = await service.getStatus('doc-uuid-999');

      expect(status).toEqual({
        id: 'doc-uuid-999',
        status: DocumentStatus.PROCESSING,
        progress: 45,
        errorMessage: null,
      });
      expect((status as Record<string, unknown>).fileName).toBeUndefined();
      expect((status as Record<string, unknown>).filePath).toBeUndefined();
      expect((status as Record<string, unknown>).docType).toBeUndefined();
    });
  });

  describe('processDocumentAsync', () => {
    const sampleDocEntity = {
      id: 'doc-uuid-5678',
      fileName: 'user-guide.pdf',
      filePath: 'uploads/mock-uuid-1234.pdf',
      status: DocumentStatus.PENDING,
      progress: 0,
      uploadedById: sampleUser.id,
      productId: 'product-uuid-1',
      docType: DocType.MANUAL,
      errorMessage: null,
      createdAt: new Date('2026-11-03T12:00:00Z'),
      updatedAt: new Date('2026-11-03T12:00:00Z'),
    };

    const sampleProductEntity = {
      id: 'product-uuid-1',
      modelCode: 'WM-100',
      category: ProductCategory.WASHING_MACHINE,
      name: 'Smart Washing Machine',
    };

    beforeEach(() => {
      mockDocumentRepository.findOne.mockResolvedValue({ ...sampleDocEntity });
      mockProductRepository.findOne.mockResolvedValue({
        ...sampleProductEntity,
      });
    });

    it('saves raw chunks with embedding=null, sets progress=20, triggers /api/v1/ingest/trigger, and completes via SSE', async () => {
      const ssePayload = [
        'event: started\ndata: {"document_id":"doc-uuid-5678","total_chunks":1,"status":"processing","progress":20}\n\n',
        'event: progress\ndata: {"document_id":"doc-uuid-5678","processed_chunks":1,"total_chunks":1,"current_batch":1,"total_batches":1,"progress":60}\n\n',
        'event: completed\ndata: {"document_id":"doc-uuid-5678","total_indexed":1,"status":"completed","progress":100}\n\n',
      ].join('');

      const mockFetch = vi
        .fn()
        // Lần gọi 1: POST /api/v1/ingest/trigger
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              status: 'accepted',
              message: 'Ingestion job started in background',
              document_id: 'doc-uuid-5678',
              stream_url: '/api/v1/ingest/stream/doc-uuid-5678',
            }),
            { status: 202, headers: { 'Content-Type': 'application/json' } },
          ),
        )
        // Lần gọi 2: GET /api/v1/ingest/stream/doc-uuid-5678
        .mockResolvedValueOnce(
          new Response(ssePayload, {
            status: 200,
            headers: { 'Content-Type': 'text/event-stream' },
          }),
        );

      vi.stubGlobal('fetch', mockFetch);

      await service.processDocumentAsync('doc-uuid-5678');

      // 1. Kiểm tra lưu chunk thô với embedding = null vào bảng document_chunks trước
      expect(mockDocumentChunkRepository.create).toHaveBeenCalledWith({
        documentId: 'doc-uuid-5678',
        chunkIndex: 0,
        content: 'Sample chunk 1',
        embedding: null,
        metadata: {
          product_model: 'WM-100',
          category: 'WASHING_MACHINE',
          doc_type: 'MANUAL',
          page_number: 1,
          file_name: 'user-guide.pdf',
          section_title: 'Introduction',
        },
      });
      expect(mockDocumentChunkRepository.save).toHaveBeenCalledTimes(1);

      // 2. Kiểm tra gọi POST /api/v1/ingest/trigger với metadata gọn nhẹ
      const [triggerUrl, triggerInit] = mockFetch.mock.calls[0];
      expect(triggerUrl).toBe('http://mock-ai:8000/api/v1/ingest/trigger');
      expect(triggerInit.method).toBe('POST');
      expect(JSON.parse(triggerInit.body as string)).toEqual({
        document_id: 'doc-uuid-5678',
        total_chunks: 1,
        metadata: {
          product_model: 'WM-100',
          category: 'washing_machine',
          doc_type: 'manual',
          file_name: 'user-guide.pdf',
        },
      });

      // 3. Kiểm tra chuỗi trạng thái progress: 10 -> 20 -> 60 -> 100 (COMPLETED)
      const savedStates = mockDocumentRepository.save.mock.calls.map(
        ([entity]) => ({
          status: entity.status,
          progress: entity.progress,
        }),
      );
      expect(savedStates).toEqual([
        { status: DocumentStatus.PROCESSING, progress: 10 },
        { status: DocumentStatus.PROCESSING, progress: 20 },
        { status: DocumentStatus.PROCESSING, progress: 60 },
        { status: DocumentStatus.COMPLETED, progress: 100 },
      ]);
    });

    it('parser throws (e.g. scanned PDF) -> FAILED with that message; fetch NOT called', async () => {
      const mockFetch = vi.fn();
      vi.stubGlobal('fetch', mockFetch);
      mockDocumentParserService.parse.mockRejectedValue(
        new Error('Scanned PDF has no extractable text'),
      );

      await service.processDocumentAsync('doc-uuid-5678');

      expect(mockFetch).not.toHaveBeenCalled();
      expect(mockDocumentRepository.save).toHaveBeenLastCalledWith(
        expect.objectContaining({
          status: DocumentStatus.FAILED,
          progress: 10,
          errorMessage: 'Scanned PDF has no extractable text',
        }),
      );
    });

    it('zero chunks after chunking -> FAILED with Document contains no text; fetch NOT called', async () => {
      const mockFetch = vi.fn();
      vi.stubGlobal('fetch', mockFetch);
      mockChunkingService.chunk.mockReturnValue([]);

      await service.processDocumentAsync('doc-uuid-5678');

      expect(mockFetch).not.toHaveBeenCalled();
      expect(mockDocumentRepository.save).toHaveBeenLastCalledWith(
        expect.objectContaining({
          status: DocumentStatus.FAILED,
          progress: 10,
          errorMessage: 'Document contains no text',
        }),
      );
    });

    it('ai-service returns 500 on trigger -> FAILED with an errorMessage containing the status', async () => {
      const mockFetch = vi.fn().mockResolvedValue(
        new Response('Internal Trigger Failure', {
          status: 500,
          statusText: 'Internal Server Error',
        }),
      );
      vi.stubGlobal('fetch', mockFetch);

      await service.processDocumentAsync('doc-uuid-5678');

      expect(mockDocumentRepository.save).toHaveBeenLastCalledWith(
        expect.objectContaining({
          status: DocumentStatus.FAILED,
          progress: 20,
          errorMessage: expect.stringMatching(/500.*Internal Trigger Failure/),
        }),
      );
    });

    it('network error / timeout (fetch rejects) -> FAILED, and processDocumentAsync resolves (does not throw)', async () => {
      const mockFetch = vi
        .fn()
        .mockRejectedValue(new Error('fetch failed: connect ECONNREFUSED'));
      vi.stubGlobal('fetch', mockFetch);

      await expect(
        service.processDocumentAsync('doc-uuid-5678'),
      ).resolves.toBeUndefined();

      expect(mockDocumentRepository.save).toHaveBeenLastCalledWith(
        expect.objectContaining({
          status: DocumentStatus.FAILED,
          progress: 20,
          errorMessage: expect.stringContaining('ECONNREFUSED'),
        }),
      );
    });

    it('truncates errorMessage to 500 chars if error message exceeds limit', async () => {
      const hugeError = 'A'.repeat(600);
      mockDocumentParserService.parse.mockRejectedValue(new Error(hugeError));

      await service.processDocumentAsync('doc-uuid-5678');

      expect(mockDocumentRepository.save).toHaveBeenLastCalledWith(
        expect.objectContaining({
          status: DocumentStatus.FAILED,
          errorMessage: 'A'.repeat(500),
        }),
      );
    });

    it('gracefully handles missing document ID without throwing', async () => {
      mockDocumentRepository.findOne.mockResolvedValue(null);

      await expect(
        service.processDocumentAsync('non-existent-uuid'),
      ).resolves.toBeUndefined();

      expect(mockDocumentParserService.parse).not.toHaveBeenCalled();
    });
  });

  describe('onApplicationBootstrap', () => {
    it('updates PENDING and PROCESSING documents to FAILED with restart message and leaves COMPLETED / FAILED untouched', async () => {
      mockDocumentRepository.update.mockResolvedValue({ affected: 2 });

      await service.onApplicationBootstrap();

      expect(mockDocumentRepository.update).toHaveBeenCalledWith(
        {
          status: In([DocumentStatus.PENDING, DocumentStatus.PROCESSING]),
        },
        {
          status: DocumentStatus.FAILED,
          errorMessage: INTERRUPTED_BY_RESTART_MESSAGE,
        },
      );
    });

    it('resolves without throwing if repository update rejects', async () => {
      mockDocumentRepository.update.mockRejectedValue(
        new Error('Database connection failed'),
      );

      await expect(service.onApplicationBootstrap()).resolves.toBeUndefined();
    });
  });
});
