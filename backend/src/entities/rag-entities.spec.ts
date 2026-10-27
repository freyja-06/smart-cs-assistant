import { describe, it, expect } from 'vitest';
import { getMetadataArgsStorage } from 'typeorm';
import {
  KnowledgeDocument,
  DocumentChunk,
  ENTITIES,
  DocType,
  DocumentStatus,
} from './index.js';

describe('RAG entities metadata (KnowledgeDocument & DocumentChunk)', () => {
  const storage = getMetadataArgsStorage();

  describe('ENTITIES array', () => {
    it('should contain KnowledgeDocument and DocumentChunk entities', () => {
      expect(ENTITIES).toContain(KnowledgeDocument);
      expect(ENTITIES).toContain(DocumentChunk);
    });
  });

  describe('KnowledgeDocument entity metadata', () => {
    it('should map to "knowledge_documents" table', () => {
      const table = storage.tables.find((t) => t.target === KnowledgeDocument);
      expect(table).toBeDefined();
      expect(table?.name).toBe('knowledge_documents');
    });

    it('should have uuid primary key on id', () => {
      const idGen = storage.generations.find(
        (g) => g.target === KnowledgeDocument && g.propertyName === 'id',
      );
      expect(idGen).toBeDefined();
      expect(idGen?.strategy).toBe('uuid');

      const idCol = storage.columns.find(
        (c) => c.target === KnowledgeDocument && c.propertyName === 'id',
      );
      expect(idCol).toBeDefined();
      expect(idCol?.options.primary).toBe(true);
    });

    it('should have snake_case DB column names for all columns', () => {
      const docColumns = storage.columns.filter((c) => c.target === KnowledgeDocument);
      const dbColumnNames = docColumns.map(
        (c) => c.options.name || c.propertyName,
      );

      for (const colName of dbColumnNames) {
        expect(colName).toMatch(/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/);
      }

      expect(dbColumnNames).toContain('id');
      expect(dbColumnNames).toContain('product_id');
      expect(dbColumnNames).toContain('doc_type');
      expect(dbColumnNames).toContain('file_name');
      expect(dbColumnNames).toContain('file_path');
      expect(dbColumnNames).toContain('status');
      expect(dbColumnNames).toContain('progress');
      expect(dbColumnNames).toContain('uploaded_by');
      expect(dbColumnNames).toContain('error_message');
      expect(dbColumnNames).toContain('created_at');
      expect(dbColumnNames).toContain('updated_at');
    });

    it('should have product_id column as nullable uuid', () => {
      const prodIdCol = storage.columns.find(
        (c) => c.target === KnowledgeDocument && c.propertyName === 'productId',
      );
      expect(prodIdCol).toBeDefined();
      expect(prodIdCol?.options.name).toBe('product_id');
      expect(prodIdCol?.options.type).toBe('uuid');
      expect(prodIdCol?.options.nullable).toBe(true);
    });

    it('should have product relation with SET NULL onDelete and join column product_id', () => {
      const prodRel = storage.relations.find(
        (r) => r.target === KnowledgeDocument && r.propertyName === 'product',
      );
      expect(prodRel).toBeDefined();
      expect(prodRel?.relationType).toBe('many-to-one');
      expect(prodRel?.options.nullable).toBe(true);
      expect(prodRel?.options.onDelete).toBe('SET NULL');

      const joinCol = storage.joinColumns.find(
        (j) => j.target === KnowledgeDocument && j.propertyName === 'product',
      );
      expect(joinCol).toBeDefined();
      expect(joinCol?.name).toBe('product_id');
    });

    it('should have doc_type as enum with DocType', () => {
      const docTypeCol = storage.columns.find(
        (c) => c.target === KnowledgeDocument && c.propertyName === 'docType',
      );
      expect(docTypeCol).toBeDefined();
      expect(docTypeCol?.options.name).toBe('doc_type');
      expect(docTypeCol?.options.type).toBe('enum');
      expect(docTypeCol?.options.enum).toEqual(DocType);
    });

    it('should have status as enum with default PENDING (pending)', () => {
      const statusCol = storage.columns.find(
        (c) => c.target === KnowledgeDocument && c.propertyName === 'status',
      );
      expect(statusCol).toBeDefined();
      expect(statusCol?.options.type).toBe('enum');
      expect(statusCol?.options.enum).toEqual(DocumentStatus);
      expect(statusCol?.options.default).toBe(DocumentStatus.PENDING);
    });

    it('should have progress as int with default 0', () => {
      const progressCol = storage.columns.find(
        (c) => c.target === KnowledgeDocument && c.propertyName === 'progress',
      );
      expect(progressCol).toBeDefined();
      expect(progressCol?.options.type).toBe('int');
      expect(progressCol?.options.default).toBe(0);
    });

    it('should have uploaded_by column as NOT NULL uuid', () => {
      const uploadedByCol = storage.columns.find(
        (c) => c.target === KnowledgeDocument && c.propertyName === 'uploadedById',
      );
      expect(uploadedByCol).toBeDefined();
      expect(uploadedByCol?.options.name).toBe('uploaded_by');
      expect(uploadedByCol?.options.type).toBe('uuid');
      expect(uploadedByCol?.options.nullable).toBeFalsy();
    });

    it('should have uploadedBy relation with RESTRICT onDelete and join column uploaded_by', () => {
      const uploadedRel = storage.relations.find(
        (r) => r.target === KnowledgeDocument && r.propertyName === 'uploadedBy',
      );
      expect(uploadedRel).toBeDefined();
      expect(uploadedRel?.relationType).toBe('many-to-one');
      expect(uploadedRel?.options.nullable).toBe(false);
      expect(uploadedRel?.options.onDelete).toBe('RESTRICT');

      const joinCol = storage.joinColumns.find(
        (j) => j.target === KnowledgeDocument && j.propertyName === 'uploadedBy',
      );
      expect(joinCol).toBeDefined();
      expect(joinCol?.name).toBe('uploaded_by');
    });

    it('should have error_message as nullable text', () => {
      const errCol = storage.columns.find(
        (c) => c.target === KnowledgeDocument && c.propertyName === 'errorMessage',
      );
      expect(errCol).toBeDefined();
      expect(errCol?.options.name).toBe('error_message');
      expect(errCol?.options.type).toBe('text');
      expect(errCol?.options.nullable).toBe(true);
    });

    it('should have one-to-many chunks relation to DocumentChunk', () => {
      const chunksRel = storage.relations.find(
        (r) => r.target === KnowledgeDocument && r.propertyName === 'chunks',
      );
      expect(chunksRel).toBeDefined();
      expect(chunksRel?.relationType).toBe('one-to-many');
    });
  });

  describe('DocumentChunk entity metadata', () => {
    it('should map to "document_chunks" table', () => {
      const table = storage.tables.find((t) => t.target === DocumentChunk);
      expect(table).toBeDefined();
      expect(table?.name).toBe('document_chunks');
    });

    it('should have uuid primary key on id', () => {
      const idGen = storage.generations.find(
        (g) => g.target === DocumentChunk && g.propertyName === 'id',
      );
      expect(idGen).toBeDefined();
      expect(idGen?.strategy).toBe('uuid');

      const idCol = storage.columns.find(
        (c) => c.target === DocumentChunk && c.propertyName === 'id',
      );
      expect(idCol).toBeDefined();
      expect(idCol?.options.primary).toBe(true);
    });

    it('should have snake_case DB column names for all columns', () => {
      const chunkColumns = storage.columns.filter((c) => c.target === DocumentChunk);
      const dbColumnNames = chunkColumns.map(
        (c) => c.options.name || c.propertyName,
      );

      for (const colName of dbColumnNames) {
        expect(colName).toMatch(/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/);
      }

      expect(dbColumnNames).toContain('id');
      expect(dbColumnNames).toContain('document_id');
      expect(dbColumnNames).toContain('content');
      expect(dbColumnNames).toContain('embedding');
      expect(dbColumnNames).toContain('metadata');
      expect(dbColumnNames).toContain('created_at');
    });

    it('should have created_at and NO updated_at', () => {
      const createdAtCol = storage.columns.find(
        (c) => c.target === DocumentChunk && (c.options.name === 'created_at' || c.propertyName === 'createdAt'),
      );
      expect(createdAtCol).toBeDefined();

      const updatedAtCol = storage.columns.find(
        (c) => c.target === DocumentChunk && (c.options.name === 'updated_at' || c.propertyName === 'updatedAt'),
      );
      expect(updatedAtCol).toBeUndefined();
    });

    it('should have document_id column as NOT NULL uuid with index', () => {
      const docIdCol = storage.columns.find(
        (c) => c.target === DocumentChunk && c.propertyName === 'documentId',
      );
      expect(docIdCol).toBeDefined();
      expect(docIdCol?.options.name).toBe('document_id');
      expect(docIdCol?.options.type).toBe('uuid');
      expect(docIdCol?.options.nullable).toBeFalsy();

      const index = storage.indices.find(
        (i) => i.target === DocumentChunk && (i.columns as string[])?.includes('documentId'),
      );
      expect(index).toBeDefined();
    });

    it('should have document relation with CASCADE onDelete and join column document_id', () => {
      const docRel = storage.relations.find(
        (r) => r.target === DocumentChunk && r.propertyName === 'document',
      );
      expect(docRel).toBeDefined();
      expect(docRel?.relationType).toBe('many-to-one');
      expect(docRel?.options.nullable).toBe(false);
      expect(docRel?.options.onDelete).toBe('CASCADE');

      const joinCol = storage.joinColumns.find(
        (j) => j.target === DocumentChunk && j.propertyName === 'document',
      );
      expect(joinCol).toBeDefined();
      expect(joinCol?.name).toBe('document_id');
    });

    it('should have content as text NOT NULL', () => {
      const contentCol = storage.columns.find(
        (c) => c.target === DocumentChunk && c.propertyName === 'content',
      );
      expect(contentCol).toBeDefined();
      expect(contentCol?.options.type).toBe('text');
      expect(contentCol?.options.nullable).toBeFalsy();
    });

    it('should have embedding column with type "vector" and length 768', () => {
      const embCol = storage.columns.find(
        (c) => c.target === DocumentChunk && c.propertyName === 'embedding',
      );
      expect(embCol).toBeDefined();
      expect(embCol?.options.type).toBe('vector');
      expect(embCol?.options.length).toBe(768);
      expect(embCol?.options.nullable).toBeFalsy();
    });

    it('should have metadata column with type "jsonb" and default "\'{}\'"', () => {
      const metaCol = storage.columns.find(
        (c) => c.target === DocumentChunk && c.propertyName === 'metadata',
      );
      expect(metaCol).toBeDefined();
      expect(metaCol?.options.type).toBe('jsonb');
      expect(typeof metaCol?.options.default).toBe('function');
      const defaultFn = metaCol?.options.default as (() => string) | undefined;
      const defaultVal = defaultFn ? defaultFn() : undefined;
      expect(defaultVal).toBe("'{}'");
    });
  });
});
