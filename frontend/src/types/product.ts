export const PRODUCT_CATEGORIES = {
  washing_machine: 'Máy giặt',
  air_conditioner: 'Điều hòa',
  fryer: 'Nồi chiên không dầu',
  network_device: 'Thiết bị mạng',
} as const;
export type ProductCategory = keyof typeof PRODUCT_CATEGORIES;
export interface Product {
  id: string;
  modelCode: string;
  name: string;
  category: ProductCategory;
  description: string | null;
  manufacturer: string | null;
  createdAt: string;
  updatedAt: string;
}
export interface ProductInput {
  modelCode: string;
  name: string;
  category: ProductCategory;
  manufacturer: string;
  description: string;
}
export interface ProductsResponse { data: Product[]; total: number }
export function validateProduct(input: ProductInput): Partial<Record<keyof ProductInput, string>> {
  const errors: Partial<Record<keyof ProductInput, string>> = {};
  if (!input.modelCode.trim() || input.modelCode.trim().length > 100) errors.modelCode = 'Mã model cần từ 1 đến 100 ký tự.';
  if (!input.name.trim() || input.name.trim().length > 255) errors.name = 'Tên sản phẩm cần từ 1 đến 255 ký tự.';
  if (!Object.hasOwn(PRODUCT_CATEGORIES, input.category)) errors.category = 'Vui lòng chọn nhóm sản phẩm hợp lệ.';
  if (input.manufacturer.trim().length > 255) errors.manufacturer = 'Nhà sản xuất tối đa 255 ký tự.';
  return errors;
}
