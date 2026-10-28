import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Package, Search, RefreshCw, ServerOff } from 'lucide-react';
import { productsApi } from '../services/products';

export default function ProductList() {
  const [search, setSearch] = useState('');
  const { data, isPending, isError, refetch, isFetching } = useQuery({ queryKey: ['products'], queryFn: productsApi.getAll });
  const products = (data?.data ?? []).filter(product => (product.name + ' ' + product.modelCode).toLocaleLowerCase().includes(search.toLocaleLowerCase()));
  return <main className="dashboard">
    <div className="page-heading"><div><span className="section-kicker">THÔNG TIN TẬP TRUNG</span><h1>Danh mục sản phẩm<span className="greeting-dot">.</span></h1><p>Hiểu rõ sản phẩm để hỗ trợ khách hàng tốt hơn.</p></div></div>
    <div className="products-toolbar"><div className="input-wrap"><Search size={18} /><input aria-label="Tìm sản phẩm" placeholder="Tìm theo tên hoặc mã sản phẩm…" value={search} onChange={e => setSearch(e.target.value)} /></div><button className="secondary-button" onClick={() => void refetch()} disabled={isFetching}><RefreshCw size={16} className={isFetching ? 'spin' : ''} /> Làm mới</button></div>
    {isPending ? <section className="empty-state" role="status"><RefreshCw className="spin" size={30} /><h2>Đang tải sản phẩm</h2><p>Thông tin của bạn sẽ xuất hiện trong giây lát.</p></section> :
    isError ? <section className="empty-state"><span className="empty-icon"><ServerOff size={30} strokeWidth={1.4} /></span><span className="section-kicker">CHƯA CÓ KẾT NỐI</span><h2>Chưa thể tải danh mục sản phẩm</h2><p>Kiểm tra kết nối với API sản phẩm rồi thử lại.<br />Bạn vẫn có thể sử dụng các chức năng tài khoản.</p><button className="primary-button" disabled={isFetching} onClick={() => void refetch()}><RefreshCw size={16} /> Thử lại</button></section> :
    products.length === 0 ? <section className="empty-state"><Package size={32} /><h2>{search ? 'Không tìm thấy sản phẩm' : 'Danh mục đang trống'}</h2><p>{search ? 'Thử tìm kiếm bằng tên hoặc mã sản phẩm khác.' : 'Sản phẩm sẽ hiển thị tại đây khi có dữ liệu.'}</p></section> :
    <><p className="result-count">{products.length} sản phẩm</p><div className="product-grid">{products.map(product => <article className="surface-card product-card" key={product.id}><div className="product-card-top"><span className="tile-icon"><Package size={22} /></span><span className="subtle-badge">{product.category.replaceAll('_', ' ')}</span></div><h2>{product.name}</h2><span className="product-code">{product.modelCode}</span>{product.description && <p>{product.description}</p>}{product.manufacturer && <footer>{product.manufacturer}</footer>}</article>)}</div></>}
  </main>;
}
