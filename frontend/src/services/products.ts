import { api } from '../lib/api';
import type { Product, ProductInput, ProductsResponse } from '../types/product';
export const productsApi = {
  getAll: async ({ signal }: { signal?: AbortSignal } = {}): Promise<ProductsResponse> =>
    (await api.get<ProductsResponse>('/products', { signal })).data,
  getOne: async (id: string): Promise<Product> =>
    (await api.get<Product>('/products/' + encodeURIComponent(id))).data,
  create: async (data: ProductInput): Promise<Product> =>
    (await api.post<Product>('/products', data)).data,
  update: async (id: string, data: ProductInput): Promise<Product> =>
    (await api.patch<Product>('/products/' + encodeURIComponent(id), data)).data,
  remove: async (id: string): Promise<void> => { await api.delete('/products/' + encodeURIComponent(id)); },
};
