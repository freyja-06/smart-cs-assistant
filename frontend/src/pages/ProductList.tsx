import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Package, Search, RefreshCw, Plus, Pencil, Trash2 } from 'lucide-react';
import { productsApi } from '../services/products';
import { useAuthStore } from '../store/authStore';
import { apiErrorMessage } from '../lib/apiError';
import { PRODUCT_CATEGORIES } from '../types/product';
import ProductDialog from '../components/ProductDialog';
import type { ProductAction } from '../components/ProductDialog';
import './Products.css';

export default function ProductList() {
  const user = useAuthStore(state => state.user);
  const isAdmin = user?.role === 'admin';
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('');
  const [action, setAction] = useState<ProductAction | null>(null);
  const [notice, setNotice] = useState('');
  const query = useQuery({ queryKey: ['products'], queryFn: ({ signal }) => productsApi.getAll({ signal }) });
  const products = (query.data?.data ?? []).filter(product =>
    (!category || product.category === category) &&
    (product.name + ' ' + product.modelCode + ' ' + (product.manufacturer ?? '')).toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));
  function open(next: ProductAction) { setNotice(''); setAction(next); }
  return <main className="dashboard products-page">
    <div className="page-heading"><div><span className="section-kicker">{isAdmin ? 'QUẢN TRỊ DANH MỤC' : 'THÔNG TIN SẢN PHẨM'}</span><h1>{isAdmin ? 'Quản lý sản phẩm' : 'Danh mục sản phẩm'}</h1><p>{isAdmin ? 'Cập nhật thông tin thiết bị để hỗ trợ khách hàng chính xác hơn.' : 'Tìm thông tin thiết bị bạn cần hỗ trợ.'}</p></div>
      {isAdmin && <button className="primary-button" onClick={() => open({ kind: 'create' })}><Plus size={19} /> Thêm sản phẩm</button>}</div>
    <div className="product-filter-bar">
      <div className="input-wrap"><Search size={19} /><input aria-label="Tìm sản phẩm" placeholder="Tìm tên, mã model hoặc nhà sản xuất…" value={search} onChange={event => setSearch(event.target.value)} /></div>
      <select aria-label="Lọc theo nhóm sản phẩm" value={category} onChange={event => setCategory(event.target.value)}><option value="">Tất cả nhóm sản phẩm</option>{Object.entries(PRODUCT_CATEGORIES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
      <button className="secondary-button" disabled={query.isFetching} onClick={() => void query.refetch()}><RefreshCw size={17} className={query.isFetching ? 'spin' : ''} /> Làm mới</button>
    </div>
    {notice && <p className="product-notice" role="status">{notice}</p>}
    {query.isError && <div className="product-error" role="alert"><p>{apiErrorMessage(query.error, 'Chưa thể tải danh mục sản phẩm. Vui lòng thử lại.')}</p><button className="secondary-button" disabled={query.isFetching} onClick={() => void query.refetch()}>Thử lại</button></div>}
    {query.isPending ? <section className="empty-state" role="status"><RefreshCw size={28} className="spin" /><h2>Đang tải sản phẩm…</h2></section> :
      query.data && <><div className="product-result-summary"><span>Hiển thị <strong>{products.length}</strong> / {query.data.total} sản phẩm</span>{query.isFetching && <span role="status">Đang cập nhật…</span>}</div>
      {products.length === 0 ? <section className="empty-state"><Package size={32} /><h2>{search || category ? 'Không tìm thấy sản phẩm' : 'Danh mục đang trống'}</h2><p>{search || category ? 'Thử từ khóa hoặc nhóm sản phẩm khác.' : 'Thêm sản phẩm để bắt đầu quản lý danh mục.'}</p>{(search || category) && <button className="secondary-button" onClick={() => { setSearch(''); setCategory(''); }}>Xóa bộ lọc</button>}</section> :
      <div className="product-table-wrap"><table className="product-table"><caption className="sr-only">Danh sách sản phẩm</caption><thead><tr><th scope="col">Sản phẩm</th><th scope="col">Mã model</th><th scope="col">Nhóm sản phẩm</th><th scope="col">Nhà sản xuất</th>{isAdmin && <th scope="col">Thao tác</th>}</tr></thead>
      <tbody>{products.map(product => <tr key={product.id}><td><strong>{product.name}</strong>{product.description && <p className="product-description">{product.description}</p>}</td><td><span className="product-model">{product.modelCode}</span></td><td><span className="product-category">{PRODUCT_CATEGORIES[product.category] ?? product.category}</span></td><td>{product.manufacturer || '—'}</td>{isAdmin && <td><div className="product-actions"><button className="product-action" aria-label={'Sửa ' + product.modelCode} onClick={() => open({ kind: 'edit', product })}><Pencil size={17} /> Sửa</button><button className="product-action product-delete" aria-label={'Xóa ' + product.modelCode} onClick={() => open({ kind: 'delete', product })}><Trash2 size={17} /> Xóa</button></div></td>}</tr>)}</tbody></table></div>}</>}
    {isAdmin && action && <ProductDialog action={action} onClose={() => setAction(null)} onSuccess={message => { setAction(null); setNotice(message); }} />}
  </main>;
}
