import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { IsEnum, IsOptional, IsUUID } from 'class-validator';
import { Transform } from 'class-transformer';
import { DocType, DocumentStatus } from '../../../entities/enums.js';

export class QueryDocumentDto {
  @ApiPropertyOptional({
    example: 'a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11',
    description: 'Filter by product ID (UUID)',
  })
  @Transform(({ value }) =>
    typeof value === 'string' && value.trim() === '' ? undefined : value,
  )
  @IsOptional()
  @IsUUID(undefined, { message: 'productId must be a valid UUID' })
  productId?: string;

  @ApiPropertyOptional({
    enum: DocType,
    example: DocType.MANUAL,
    description: 'Filter by document type',
  })
  @Transform(({ value }) =>
    typeof value === 'string' && value.trim() === '' ? undefined : value,
  )
  @IsOptional()
  @IsEnum(DocType, { message: 'docType must be a valid DocType enum value' })
  docType?: DocType;

  @ApiPropertyOptional({
    enum: DocumentStatus,
    example: DocumentStatus.COMPLETED,
    description: 'Filter by document processing status',
  })
  @Transform(({ value }) =>
    typeof value === 'string' && value.trim() === '' ? undefined : value,
  )
  @IsOptional()
  @IsEnum(DocumentStatus, {
    message: 'status must be a valid DocumentStatus enum value',
  })
  status?: DocumentStatus;
}

export class DocumentResponseDto {
  @ApiProperty({ example: 'b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22' })
  id: string;

  @ApiProperty({ example: 'user-manual.pdf' })
  fileName: string;

  @ApiProperty({ enum: DocType, example: DocType.MANUAL })
  docType: DocType;

  @ApiPropertyOptional({
    example: 'a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11',
    nullable: true,
  })
  productId: string | null;

  @ApiProperty({ enum: DocumentStatus, example: DocumentStatus.PENDING })
  status: DocumentStatus;

  @ApiProperty({ example: 0 })
  progress: number;

  @ApiPropertyOptional({ example: null, nullable: true })
  errorMessage: string | null;

  @ApiProperty({ example: 'c2eebc99-9c0b-4ef8-bb6d-6bb9bd380a33' })
  uploadedById: string;

  @ApiProperty({ example: '2026-11-03T12:00:00.000Z' })
  createdAt: Date;

  @ApiProperty({ example: '2026-11-03T12:00:00.000Z' })
  updatedAt: Date;
}

export class PaginatedDocumentsResponseDto {
  @ApiProperty({ type: [DocumentResponseDto] })
  data: DocumentResponseDto[];

  @ApiProperty({ example: 1 })
  total: number;
}

export class DocumentStatusDto {
  @ApiProperty({ example: 'b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22' })
  id: string;

  @ApiProperty({ enum: DocumentStatus, example: DocumentStatus.PENDING })
  status: DocumentStatus;

  @ApiProperty({ example: 0 })
  progress: number;

  @ApiPropertyOptional({ example: null, nullable: true })
  errorMessage: string | null;
}
