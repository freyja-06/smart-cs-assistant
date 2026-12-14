import {
  IsArray,
  IsBoolean,
  IsDateString,
  IsIn,
  IsInt,
  IsNotEmpty,
  IsOptional,
  IsString,
  Min,
  ValidateNested,
} from 'class-validator';
import { Type } from 'class-transformer';
import type {
  CatalogOperationalCounts,
  DocumentCatalogEntry,
  DocumentCatalogSnapshot,
  DocumentCatalogStatus,
} from '../document-catalog.types.js';

export class CatalogOperationalCountsDto implements CatalogOperationalCounts {
  @IsInt()
  @Min(0)
  pending!: number;

  @IsInt()
  @Min(0)
  processing!: number;

  @IsInt()
  @Min(0)
  failed!: number;
}

export class DocumentCatalogEntryDto implements DocumentCatalogEntry {
  @IsString()
  @IsNotEmpty()
  document_id!: string;

  @IsString()
  @IsNotEmpty()
  file_name!: string;

  @IsString()
  @IsNotEmpty()
  normalized_file_name!: string;

  @IsString()
  @IsNotEmpty()
  doc_type!: string;

  @IsOptional()
  @IsString()
  manufacturer!: string | null;

  @IsOptional()
  @IsString()
  brand!: string | null;

  @IsOptional()
  @IsString()
  product_model!: string | null;

  @IsOptional()
  @IsString()
  product_name?: string | null;

  @IsOptional()
  @IsString()
  category!: string | null;

  @IsArray()
  @IsString({ each: true })
  section_titles!: string[];

  @IsInt()
  @Min(0)
  total_chunks!: number;

  @IsInt()
  @Min(0)
  indexed_chunks!: number;

  @IsIn(['pending', 'processing', 'completed', 'failed'])
  status!: DocumentCatalogStatus;

  @IsBoolean()
  retrieval_ready!: boolean;
}

export class DocumentCatalogSnapshotDto implements DocumentCatalogSnapshot {
  @IsString()
  @IsNotEmpty()
  version!: string;

  @IsDateString()
  generated_at!: string;

  @IsInt()
  @Min(0)
  total_documents!: number;

  @IsInt()
  @Min(0)
  retrieval_ready_count!: number;

  @ValidateNested()
  @Type(() => CatalogOperationalCountsDto)
  operational_counts!: CatalogOperationalCountsDto;

  @IsArray()
  @ValidateNested({ each: true })
  @Type(() => DocumentCatalogEntryDto)
  entries!: DocumentCatalogEntryDto[];
}
