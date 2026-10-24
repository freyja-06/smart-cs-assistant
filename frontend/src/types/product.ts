export interface Product {
  id: string;
  modelCode: string;
  name: string;
  category: string;
  description?: string;
  manufacturer?: string;
  createdAt: string;
  updatedAt: string;
}

export interface ProductsResponse {
  data: Product[];
  total: number;
}
