import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { KnowledgeDocument } from '../../entities/knowledge-document.entity.js';
import { DocumentChunk } from '../../entities/document-chunk.entity.js';
import { Product } from '../../entities/product.entity.js';
import { AuthModule } from '../auth/auth.module.js';
import { ChunkingService } from './chunking.service.js';
import { DocumentParserService } from './document-parser.service.js';
import { DocumentsController } from './documents.controller.js';
import { DocumentsService } from './documents.service.js';
import { DocumentCatalogRepository } from './catalog/document-catalog.repository.js';
import { DocumentCatalogService } from './catalog/document-catalog.service.js';
import { DocumentCatalogRefreshService } from './catalog/document-catalog-refresh.service.js';
import { DocumentCatalogPublisher } from './catalog/document-catalog-publisher.service.js';
import { DocumentCatalogInternalController } from './catalog/document-catalog.internal.controller.js';

@Module({
  imports: [
    TypeOrmModule.forFeature([KnowledgeDocument, Product, DocumentChunk]),
    AuthModule,
  ],
  controllers: [DocumentsController, DocumentCatalogInternalController],
  providers: [
    DocumentsService,
    DocumentParserService,
    ChunkingService,
    DocumentCatalogRepository,
    DocumentCatalogService,
    DocumentCatalogPublisher,
    DocumentCatalogRefreshService,
  ],
  exports: [
    DocumentsService,
    DocumentParserService,
    ChunkingService,
    DocumentCatalogService,
    DocumentCatalogRefreshService,
  ],
})
export class DocumentsModule {}
