import { describe, it, expect } from 'vitest';
import { plainToInstance } from 'class-transformer';
import { validate } from 'class-validator';
import { ProductCategory } from '../../../entities/enums.js';
import { CreateProductDto, UpdateProductDto } from './product.dto.js';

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
