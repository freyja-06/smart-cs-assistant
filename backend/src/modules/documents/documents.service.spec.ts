import { describe, it, expect, beforeEach, vi, afterEach } from 'vitest';
import { Test, TestingModule } from '@nestjs/testing';
import { getRepositoryToken } from '@nestjs/typeorm';
import { BadRequestException, NotFoundException } from '@nestjs/common';
import * as fs from 'node:fs';
import { DocumentsService } from './documents.service.js';
import { KnowledgeDocument } from '../../entities/knowledge-document.entity.js';
import { Product } from '../../entities/product.entity.js';
import { DocType, DocumentStatus, UserRole } from '../../entities/enums.js';
import type { JwtUser } from '../auth/auth.types.js';

describe('DocumentsService', () => {
  let service: DocumentsService;
  let mockDocumentRepository: {
    create: ReturnType<typeof vi.fn>;
    save: ReturnType<typeof vi.fn>;
    findOne: ReturnType<typeof vi.fn>;
    findAndCount: ReturnType<typeof vi.fn>;
  };
  let mockProductRepository: {
    findOne: ReturnType<typeof vi.fn>;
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
    };

    mockProductRepository = {
      findOne: vi.fn(),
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
      ],
    }).compile();

    service = module.get<DocumentsService>(DocumentsService);
  });

  afterEach(() => {
    vi.restoreAllMocks();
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
});
