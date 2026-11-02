import { describe, it, expect, beforeEach, vi } from 'vitest';
import { Test, TestingModule } from '@nestjs/testing';
import { getRepositoryToken } from '@nestjs/typeorm';
import { QueryFailedError } from 'typeorm';
import { ConflictException, NotFoundException } from '@nestjs/common';
import { ProductsService } from './products.service.js';
import { Product } from '../../entities/product.entity.js';
import { ProductCategory } from '../../entities/enums.js';

describe('ProductsService', () => {
  let service: ProductsService;
  let mockRepository: {
    create: ReturnType<typeof vi.fn>;
    save: ReturnType<typeof vi.fn>;
    findOne: ReturnType<typeof vi.fn>;
    remove: ReturnType<typeof vi.fn>;
    findAndCount: ReturnType<typeof vi.fn>;
    metadata: unknown;
  };

  const sampleProductDto = {
    modelCode: 'RT-AX57',
    name: 'RT-AX57',
    category: ProductCategory.NETWORK_DEVICE,
    manufacturer: 'ASUS',
  };

  beforeEach(async () => {
    mockRepository = {
      create: vi.fn((dto) => ({ id: 'mock-uuid', ...dto })),
      save: vi.fn((entity) => Promise.resolve(entity)),
      findOne: vi.fn(),
      remove: vi.fn(),
      findAndCount: vi.fn(),
      metadata: {
        uniques: [
          {
            name: 'UQ_products_model_code',
            columns: [{ propertyName: 'modelCode' }],
          },
        ],
      },
    };

    const module: TestingModule = await Test.createTestingModule({
      providers: [
        ProductsService,
        {
          provide: getRepositoryToken(Product),
          useValue: mockRepository,
        },
      ],
    }).compile();

    service = module.get<ProductsService>(ProductsService);
  });

  describe('create', () => {
    it('throws ConflictException when duplicate model_code violates unique constraint', async () => {
      mockRepository.save.mockRejectedValue(
        Object.assign(new QueryFailedError('INSERT ...', [], new Error()), {
          driverError: {
            code: '23505',
            constraint: 'UQ_products_model_code',
          },
        }),
      );

      await expect(service.create(sampleProductDto)).rejects.toThrow(
        ConflictException,
      );
      await expect(service.create(sampleProductDto)).rejects.toThrow(
        'Model code already exists',
      );
    });

    it('rethrows unrelated unique violation on create', async () => {
      const unrelatedUniqueError = Object.assign(
        new QueryFailedError('INSERT ...', [], new Error()),
        {
          driverError: {
            code: '23505',
            constraint: 'UQ_products_other',
          },
        },
      );
      mockRepository.save.mockRejectedValue(unrelatedUniqueError);

      await expect(service.create(sampleProductDto)).rejects.toThrow(
        unrelatedUniqueError,
      );
    });

    it('rethrows unrelated DB error on create', async () => {
      const unrelatedError = new Error('Connection terminated');
      mockRepository.save.mockRejectedValue(unrelatedError);

      await expect(service.create(sampleProductDto)).rejects.toThrow(
        unrelatedError,
      );
    });
  });

  describe('update', () => {
    it('throws NotFoundException when product does not exist', async () => {
      mockRepository.findOne.mockResolvedValue(null);

      await expect(
        service.update('non-existent-id', sampleProductDto),
      ).rejects.toThrow(NotFoundException);
    });

    it('throws ConflictException when update creates duplicate model_code', async () => {
      mockRepository.findOne.mockResolvedValue({
        id: 'existing-id',
        modelCode: 'OLD-CODE',
      });
      mockRepository.save.mockRejectedValue(
        Object.assign(new QueryFailedError('UPDATE ...', [], new Error()), {
          driverError: {
            code: '23505',
            constraint: 'UQ_products_model_code',
          },
        }),
      );

      await expect(
        service.update('existing-id', sampleProductDto),
      ).rejects.toThrow(ConflictException);
      await expect(
        service.update('existing-id', sampleProductDto),
      ).rejects.toThrow('Model code already exists');
    });

    it('rethrows unrelated unique violation on update', async () => {
      mockRepository.findOne.mockResolvedValue({ id: 'existing-id' });
      const unrelatedUniqueError = Object.assign(
        new QueryFailedError('UPDATE ...', [], new Error()),
        {
          driverError: {
            code: '23505',
            constraint: 'UQ_products_other',
          },
        },
      );
      mockRepository.save.mockRejectedValue(unrelatedUniqueError);

      await expect(
        service.update('existing-id', sampleProductDto),
      ).rejects.toThrow(unrelatedUniqueError);
    });

    it('rethrows unrelated DB error on update', async () => {
      mockRepository.findOne.mockResolvedValue({ id: 'existing-id' });
      const unrelatedError = new Error('Disk full');
      mockRepository.save.mockRejectedValue(unrelatedError);

      await expect(
        service.update('existing-id', sampleProductDto),
      ).rejects.toThrow(unrelatedError);
    });
  });

  describe('remove', () => {
    it('throws NotFoundException when product does not exist', async () => {
      mockRepository.findOne.mockResolvedValue(null);

      await expect(service.remove('non-existent-id')).rejects.toThrow(
        NotFoundException,
      );
    });

    it('throws ConflictException when product is referenced by support tickets', async () => {
      mockRepository.findOne.mockResolvedValue({ id: 'referenced-id' });
      mockRepository.remove.mockRejectedValue(
        Object.assign(new QueryFailedError('DELETE ...', [], new Error()), {
          driverError: {
            code: '23503',
            detail:
              'Key (id)=(referenced-id) is still referenced from table "support_tickets".',
          },
        }),
      );

      await expect(service.remove('referenced-id')).rejects.toThrow(
        ConflictException,
      );
      await expect(service.remove('referenced-id')).rejects.toThrow(
        'Product is referenced by support tickets and cannot be deleted',
      );
    });

    it('rethrows unrelated DB error on remove', async () => {
      mockRepository.findOne.mockResolvedValue({ id: 'some-id' });
      const unrelatedError = new Error('Database disconnected');
      mockRepository.remove.mockRejectedValue(unrelatedError);

      await expect(service.remove('some-id')).rejects.toThrow(unrelatedError);
    });
  });
});
