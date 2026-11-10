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

@Module({
  imports: [
    TypeOrmModule.forFeature([KnowledgeDocument, Product, DocumentChunk]),
    AuthModule,
  ],
  controllers: [DocumentsController],
  providers: [DocumentsService, DocumentParserService, ChunkingService],
  exports: [DocumentsService, DocumentParserService, ChunkingService],
})
export class DocumentsModule {}
