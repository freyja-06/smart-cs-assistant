import { IsEnum, IsOptional, IsUUID } from 'class-validator';
import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { Transform } from 'class-transformer';
import { DocType } from '../../../entities/enums.js';

export class UploadDocumentDto {
  @ApiProperty({
    enum: DocType,
    example: DocType.MANUAL,
    description: 'Document type',
  })
  @IsEnum(DocType, { message: 'docType must be a valid DocType enum value' })
  docType: DocType;

  @ApiPropertyOptional({
    example: 'a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11',
    description: 'Optional associated product ID (UUID)',
  })
  @Transform(({ value }) =>
    typeof value === 'string' && value.trim() === '' ? undefined : value,
  )
  @IsOptional()
  @IsUUID(undefined, { message: 'productId must be a valid UUID' })
  productId?: string;
}
