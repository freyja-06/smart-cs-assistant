import {
  Injectable,
  NotFoundException,
  ConflictException,
  Optional,
} from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import { Product } from '../../entities/product.entity.js';
import { DocumentCatalogRefreshService } from '../documents/catalog/document-catalog-refresh.service.js';
import { CreateProductDto, UpdateProductDto } from './dto/product.dto.js';
import {
  uniqueViolationColumn,
  isForeignKeyViolation,
} from '../../common/db-errors.js';

@Injectable()
export class ProductsService {
  constructor(
    @InjectRepository(Product)
    private productsRepository: Repository<Product>,
    @Optional()
    private readonly catalogRefreshService?: DocumentCatalogRefreshService,
  ) {}

  async create(createProductDto: CreateProductDto): Promise<Product> {
    const product = this.productsRepository.create(createProductDto);
    try {
      const saved = await this.productsRepository.save(product);
      this.catalogRefreshService?.requestRefresh('product-created');
      return saved;
    } catch (error) {
      if (
        uniqueViolationColumn(error, this.productsRepository.metadata) ===
        'modelCode'
      ) {
        throw new ConflictException('Model code already exists');
      }
      throw error;
    }
  }

  async findAll(): Promise<{ data: Product[]; total: number }> {
    const [data, total] = await this.productsRepository.findAndCount({
      order: { createdAt: 'DESC' },
    });
    return { data, total };
  }

  async findOne(id: string): Promise<Product> {
    const product = await this.productsRepository.findOne({ where: { id } });
    if (!product) {
      throw new NotFoundException(`Product with ID ${id} not found`);
    }
    return product;
  }

  async update(
    id: string,
    updateProductDto: UpdateProductDto,
  ): Promise<Product> {
    const product = await this.findOne(id);
    Object.assign(product, updateProductDto);
    try {
      const saved = await this.productsRepository.save(product);
      this.catalogRefreshService?.requestRefresh('product-updated');
      return saved;
    } catch (error) {
      if (
        uniqueViolationColumn(error, this.productsRepository.metadata) ===
        'modelCode'
      ) {
        throw new ConflictException('Model code already exists');
      }
      throw error;
    }
  }

  async remove(id: string): Promise<void> {
    const product = await this.findOne(id);
    try {
      await this.productsRepository.remove(product);
      this.catalogRefreshService?.requestRefresh('product-deleted');
    } catch (error) {
      if (isForeignKeyViolation(error)) {
        throw new ConflictException(
          'Product is referenced by support tickets and cannot be deleted',
        );
      }
      throw error;
    }
  }
}
