import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { X } from 'lucide-react';
import { productsApi } from '../services/products';
import { apiErrorMessage } from '../lib/apiError';
import { PRODUCT_CATEGORIES, validateProduct } from '../types/product';
import type { Product, ProductInput, ProductCategory } from '../types/product';

export type ProductAction = { kind: 'create' } | { kind: 'edit' | 'delete'; product: Product };
export default function ProductDialog({ action, onClose, onSuccess }: {
  action: ProductAction; onClose: () => void; onSuccess: (message: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const client = useQueryClient();
  const product = action.kind === 'create' ? undefined : action.product;
  const deleting = action.kind === 'delete';
  const title = deleting ? 'Xóa sản phẩm?' : product ? 'Sửa sản phẩm' : 'Thêm sản phẩm';
  const [values, setValues] = useState<ProductInput>({
    modelCode: product?.modelCode ?? '', name: product?.name ?? '',
    category: product?.category ?? 'washing_machine',
    manufacturer: product?.manufacturer ?? '', description: product?.description ?? '',
  });
  const [errors, setErrors] = useState<ReturnType<typeof validateProduct>>({});
  const mutation = useMutation({
    mutationFn: async (input: ProductInput) => {
      if (action.kind === 'delete') return productsApi.remove(action.product.id);
      if (action.kind === 'edit') return productsApi.update(action.product.id, input);
      return productsApi.create(input);
    },
    onSuccess: () => {
      // Refetch rather than optimistic deletion: failed writes must never hide real data.
      void client.invalidateQueries({ queryKey: ['products'] });
      onSuccess(deleting ? 'Đã xóa sản phẩm.' : product ? 'Đã cập nhật sản phẩm.' : 'Đã thêm sản phẩm.');
    },
  });
  useEffect(() => {
    const element = dialog.current!;
    const previous = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    element.showModal(); element.querySelector<HTMLElement>('[data-initial-focus]')?.focus();
    return () => { element.close(); document.body.style.overflow = overflow; previous?.focus(); };
  }, []);
  function change<K extends keyof ProductInput>(field: K, value: ProductInput[K]) {
    setValues(current => ({ ...current, [field]: value }));
    setErrors(current => ({ ...current, [field]: undefined }));
    mutation.reset();
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (mutation.isPending) return;
    const input = { ...values, name: values.name.trim(), modelCode: values.modelCode.trim(), manufacturer: values.manufacturer.trim(), description: values.description.trim() };
    const next = deleting ? {} : validateProduct(input);
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate(input);
  }
  return <dialog ref={dialog} className="product-dialog" aria-labelledby="product-dialog-title"
    onCancel={event => { event.preventDefault(); if (!mutation.isPending) onClose(); }}>
    <form onSubmit={submit} noValidate aria-busy={mutation.isPending}>
      <header className="product-dialog-header"><div><span className="section-kicker">QUẢN LÝ DANH MỤC</span><h2 id="product-dialog-title">{title}</h2></div>
        <button type="button" className="icon-button" aria-label="Đóng hộp thoại" disabled={mutation.isPending} onClick={onClose}><X size={21} /></button></header>
      <div className="product-dialog-body">
        {deleting ? <><p>Bạn có chắc muốn xóa <strong>{product?.name}</strong>?</p><p className="product-muted">Mã model: {product?.modelCode}. Thao tác này không thể hoàn tác. Sản phẩm đang gắn với phiếu hỗ trợ sẽ không thể xóa.</p></> :
        <fieldset disabled={mutation.isPending} className="product-fields">
          {(['modelCode', 'name'] as const).map(field => <div key={field}><label htmlFor={'product-' + field}>{field === 'modelCode' ? 'Mã model' : 'Tên sản phẩm'} <span aria-hidden="true">*</span></label>
            <input id={'product-' + field} name={field} required maxLength={field === 'modelCode' ? 100 : 255} data-initial-focus={field === 'modelCode' ? '' : undefined} value={values[field]} onChange={event => change(field, event.target.value)} aria-invalid={!!errors[field]} aria-describedby={errors[field] ? field + '-error' : undefined} />
            {errors[field] && <p className="product-field-error" id={field + '-error'} role="alert">{errors[field]}</p>}</div>)}
          <div><label htmlFor="product-category">Nhóm sản phẩm <span aria-hidden="true">*</span></label><select id="product-category" required value={values.category} onChange={event => change('category', event.target.value as ProductCategory)} aria-invalid={!!errors.category}>
            {Object.entries(PRODUCT_CATEGORIES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>{errors.category && <p className="product-field-error" role="alert">{errors.category}</p>}</div>
          <div><label htmlFor="product-manufacturer">Nhà sản xuất</label><input id="product-manufacturer" maxLength={255} value={values.manufacturer} onChange={event => change('manufacturer', event.target.value)} aria-invalid={!!errors.manufacturer} />{errors.manufacturer && <p className="product-field-error" role="alert">{errors.manufacturer}</p>}</div>
          <div className="product-field-wide"><label htmlFor="product-description">Mô tả</label><textarea id="product-description" rows={4} value={values.description} onChange={event => change('description', event.target.value)} placeholder="Thông tin và đặc điểm của sản phẩm…" /></div>
        </fieldset>}
        {mutation.isError && <p className="product-error" role="alert">{apiErrorMessage(mutation.error, 'Không thể lưu thay đổi. Vui lòng thử lại.')}</p>}
      </div>
      <footer className="product-dialog-footer"><button type="button" className="secondary-button" data-initial-focus={deleting ? '' : undefined} disabled={mutation.isPending} onClick={onClose}>Hủy</button><button className={deleting ? 'product-danger-button' : 'primary-button'} disabled={mutation.isPending}>{mutation.isPending ? 'Đang xử lý…' : deleting ? 'Xóa sản phẩm' : 'Lưu sản phẩm'}</button></footer>
    </form>
  </dialog>;
}
