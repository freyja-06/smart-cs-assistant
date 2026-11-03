import {
  Injectable,
  NotFoundException,
  BadRequestException,
} from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { FindOptionsWhere, Repository } from 'typeorm';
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

@Injectable()
export class DocumentsService {
  constructor(
    @InjectRepository(KnowledgeDocument)
    private readonly documentRepository: Repository<KnowledgeDocument>,
    @InjectRepository(Product)
    private readonly productRepository: Repository<Product>,
  ) {}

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
