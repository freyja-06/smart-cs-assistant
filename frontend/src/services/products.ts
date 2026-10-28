import { api } from './api';
import type { Product, ProductsResponse } from '../types/product';

export const productsApi = {
  getAll: () => api.get<ProductsResponse>('/products'),
  getOne: (id: string) => api.get<Product>(`/products/${id}`),
  create: (data: Omit<Product, 'id' | 'createdAt' | 'updatedAt'>) =>
    api.post<Product>('/products', data),
};
