import {
  IsString,
  IsNotEmpty,
  IsOptional,
  MaxLength,
  IsEnum,
} from 'class-validator';
import { ApiProperty, ApiPropertyOptional, PartialType } from '@nestjs/swagger';
import { ProductCategory } from '../../../entities/enums.js';

export class CreateProductDto {
  @ApiProperty({ example: 'WM-2024-INV' })
  @IsString()
  @IsNotEmpty()
  @MaxLength(100)
  modelCode: string;

  @ApiProperty({ example: 'Smart Inverter Washing Machine' })
  @IsString()
  @IsNotEmpty()
  @MaxLength(255)
  name: string;

  @ApiProperty({
    enum: ProductCategory,
    example: ProductCategory.WASHING_MACHINE,
  })
  @IsEnum(ProductCategory)
  @IsNotEmpty()
  category: ProductCategory;

  @ApiPropertyOptional({ example: '9kg capacity, AI washing mode' })
  @IsString()
  @IsOptional()
  description?: string;

  @ApiPropertyOptional({ example: 'Samsung' })
  @IsString()
  @IsOptional()
  @MaxLength(255)
  manufacturer?: string;
}

export class UpdateProductDto extends PartialType(CreateProductDto) {}
