import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { KnowledgeDocument } from '../../entities/knowledge-document.entity.js';
import { Product } from '../../entities/product.entity.js';
import { AuthModule } from '../auth/auth.module.js';
import { DocumentParserService } from './document-parser.service.js';
import { DocumentsController } from './documents.controller.js';
import { DocumentsService } from './documents.service.js';

@Module({
  imports: [TypeOrmModule.forFeature([KnowledgeDocument, Product]), AuthModule],
  controllers: [DocumentsController],
  providers: [DocumentsService, DocumentParserService],
  exports: [DocumentsService, DocumentParserService],
})
export class DocumentsModule {}
