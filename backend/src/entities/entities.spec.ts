import { describe, it, expect } from 'vitest';
import { getMetadataArgsStorage } from 'typeorm';
import { plainToInstance } from 'class-transformer';
import { validate } from 'class-validator';
import { CreateProductDto, UpdateProductDto } from '../modules/products/dto/product.dto.js';
import {
  User,
  Product,
  KnowledgeDocument,
  DocumentChunk,
  ChatConversation,
  ChatMessage,
  SupportTicket,
  TicketMessage,
  ENTITIES,
  UserRole,
  ProductCategory,
  DocType,
  DocumentStatus,
  ConversationStatus,
  ChatSender,
  TicketStatus,
  TicketSender,
} from './index.js';

describe('Entity foundation and enums', () => {
  const storage = getMetadataArgsStorage();

  describe('Enums', () => {
    it('should define UserRole enum with expected values', () => {
      expect(Object.values(UserRole)).toEqual(['admin', 'user']);
    });

    it('should define ProductCategory enum with expected values', () => {
      expect(Object.values(ProductCategory)).toEqual([
        'washing_machine',
        'air_conditioner',
        'fryer',
        'network_device',
      ]);
    });

    it('should define DocType enum with expected values', () => {
      expect(Object.values(DocType)).toEqual([
        'manual',
        'guide',
        'faq',
        'safety',
        'catalog',
        'dimensions',
        'warranty_policy',
        'other',
      ]);
    });

    it('should define DocumentStatus enum with expected values', () => {
      expect(Object.values(DocumentStatus)).toEqual([
        'pending',
        'processing',
        'completed',
        'failed',
      ]);
    });

    it('should define ConversationStatus enum with expected values', () => {
      expect(Object.values(ConversationStatus)).toEqual([
        'active',
        'closed',
      ]);
    });

    it('should define ChatSender enum with expected values', () => {
      expect(Object.values(ChatSender)).toEqual(['user', 'assistant']);
    });

    it('should define TicketStatus enum with expected values', () => {
      expect(Object.values(TicketStatus)).toEqual([
        'open',
        'in_progress',
        'closed',
      ]);
    });

    it('should define TicketSender enum with expected values', () => {
      expect(Object.values(TicketSender)).toEqual(['admin', 'user']);
    });
  });

  describe('ENTITIES array', () => {
    it('should contain all 8 entities in order', () => {
      expect(ENTITIES).toEqual([
        User,
        Product,
        KnowledgeDocument,
        DocumentChunk,
        ChatConversation,
        ChatMessage,
        SupportTicket,
        TicketMessage,
      ]);
    });
  });

  describe('User entity metadata', () => {
    it('should map to "users" table', () => {
      const table = storage.tables.find((t) => t.target === User);
      expect(table).toBeDefined();
      expect(table?.name).toBe('users');
    });

    it('should have uuid primary key on id', () => {
      const idGeneration = storage.generations.find(
        (g) => g.target === User && g.propertyName === 'id',
      );
      expect(idGeneration).toBeDefined();
      expect(idGeneration?.strategy).toBe('uuid');

      const idColumn = storage.columns.find(
        (c) => c.target === User && c.propertyName === 'id',
      );
      expect(idColumn).toBeDefined();
      expect(idColumn?.options.primary).toBe(true);
    });

    it('should have snake_case DB column names for all columns', () => {
      const userColumns = storage.columns.filter((c) => c.target === User);
      const dbColumnNames = userColumns.map(
        (c) => c.options.name || c.propertyName,
      );

      for (const colName of dbColumnNames) {
        expect(colName).toMatch(/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/);
      }

      expect(dbColumnNames).toContain('id');
      expect(dbColumnNames).toContain('email');
      expect(dbColumnNames).toContain('password_hash');
      expect(dbColumnNames).toContain('role');
      expect(dbColumnNames).toContain('full_name');
      expect(dbColumnNames).toContain('created_at');
      expect(dbColumnNames).toContain('updated_at');
    });

    it('should have unique email', () => {
      const emailCol = storage.columns.find(
        (c) => c.target === User && c.propertyName === 'email',
      );
      expect(emailCol).toBeDefined();
      expect(emailCol?.options.unique).toBe(true);
    });

    it('should have role as enum with default USER', () => {
      const roleCol = storage.columns.find(
        (c) => c.target === User && c.propertyName === 'role',
      );
      expect(roleCol).toBeDefined();
      expect(roleCol?.options.type).toBe('enum');
      expect(roleCol?.options.enum).toEqual(UserRole);
      expect(roleCol?.options.default).toBe(UserRole.USER);
    });

    it('should have full_name as NOT NULL (not nullable)', () => {
      const fullNameCol = storage.columns.find(
        (c) => c.target === User && c.propertyName === 'fullName',
      );
      expect(fullNameCol).toBeDefined();
      expect(fullNameCol?.options.name).toBe('full_name');
      expect(fullNameCol?.options.nullable).toBeFalsy();
    });
  });

  describe('Product entity metadata', () => {
    it('should map to "products" table', () => {
      const table = storage.tables.find((t) => t.target === Product);
      expect(table).toBeDefined();
      expect(table?.name).toBe('products');
    });

    it('should have uuid primary key on id', () => {
      const idGeneration = storage.generations.find(
        (g) => g.target === Product && g.propertyName === 'id',
      );
      expect(idGeneration).toBeDefined();
      expect(idGeneration?.strategy).toBe('uuid');

      const idColumn = storage.columns.find(
        (c) => c.target === Product && c.propertyName === 'id',
      );
      expect(idColumn).toBeDefined();
      expect(idColumn?.options.primary).toBe(true);
    });

    it('should have snake_case DB column names for all columns', () => {
      const productColumns = storage.columns.filter((c) => c.target === Product);
      const dbColumnNames = productColumns.map(
        (c) => c.options.name || c.propertyName,
      );

      for (const colName of dbColumnNames) {
        expect(colName).toMatch(/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/);
      }

      expect(dbColumnNames).toContain('id');
      expect(dbColumnNames).toContain('model_code');
      expect(dbColumnNames).toContain('name');
      expect(dbColumnNames).toContain('category');
      expect(dbColumnNames).toContain('description');
      expect(dbColumnNames).toContain('manufacturer');
      expect(dbColumnNames).toContain('created_at');
      expect(dbColumnNames).toContain('updated_at');
    });

    it('should have unique model_code', () => {
      const modelCodeCol = storage.columns.find(
        (c) => c.target === Product && c.propertyName === 'modelCode',
      );
      expect(modelCodeCol).toBeDefined();
      expect(modelCodeCol?.options.name).toBe('model_code');
      expect(modelCodeCol?.options.unique).toBe(true);
    });

    it('should have category as enum with ProductCategory', () => {
      const categoryCol = storage.columns.find(
        (c) => c.target === Product && c.propertyName === 'category',
      );
      expect(categoryCol).toBeDefined();
      expect(categoryCol?.options.type).toBe('enum');
      expect(categoryCol?.options.enum).toEqual(ProductCategory);
    });

    it('should keep description and manufacturer nullable', () => {
      const descCol = storage.columns.find(
        (c) => c.target === Product && c.propertyName === 'description',
      );
      expect(descCol).toBeDefined();
      expect(descCol?.options.nullable).toBe(true);

      const mfgCol = storage.columns.find(
        (c) => c.target === Product && c.propertyName === 'manufacturer',
      );
      expect(mfgCol).toBeDefined();
      expect(mfgCol?.options.nullable).toBe(true);
    });
  });

  describe('Product DTO category validation', () => {
    it('should validate valid ProductCategory in CreateProductDto', async () => {
      const dto = plainToInstance(CreateProductDto, {
        modelCode: 'WM-001',
        name: 'Washing Machine A',
        category: ProductCategory.WASHING_MACHINE,
      });
      const errors = await validate(dto);
      expect(errors).toHaveLength(0);
    });

    it('should reject invalid category in CreateProductDto', async () => {
      const dto = plainToInstance(CreateProductDto, {
        modelCode: 'WM-001',
        name: 'Washing Machine A',
        category: 'invalid_category',
      });
      const errors = await validate(dto);
      expect(errors).toHaveLength(1);
      expect(errors[0].property).toBe('category');
    });

    it('should validate valid ProductCategory in UpdateProductDto', async () => {
      const dto = plainToInstance(UpdateProductDto, {
        category: ProductCategory.AIR_CONDITIONER,
      });
      const errors = await validate(dto);
      expect(errors).toHaveLength(0);
    });

    it('should reject invalid category in UpdateProductDto', async () => {
      const dto = plainToInstance(UpdateProductDto, {
        category: 'not_a_category',
      });
      const errors = await validate(dto);
      expect(errors).toHaveLength(1);
      expect(errors[0].property).toBe('category');
    });
  });
});

