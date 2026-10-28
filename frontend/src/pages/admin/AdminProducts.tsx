import { useState } from 'react';
import { Package, Search } from 'lucide-react';
import { MOCK_AUTH_ENABLED } from '../../lib/authMode';
const demoProducts = [
  { model: 'WM-INV-X200', name: 'Máy giặt Inverter', category: 'Máy giặt' },
  { model: 'AC-COOL-X100', name: 'Điều hòa', category: 'Điều hòa' },
  { model: 'AF-HOME-X300', name: 'Nồi chiên không dầu', category: 'Nồi chiên' },
  { model: 'RT-WIFI-X400', name: 'Bộ định tuyến Wi-Fi', category: 'Thiết bị mạng' },
];
export default function AdminProducts() {
  const [search, setSearch] = useState('');
  const products = (MOCK_AUTH_ENABLED ? demoProducts : []).filter(product => (product.model + ' ' + product.name).toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));
  return <main className="dashboard">
    <div className="page-heading"><div><span className="section-kicker">QUẢN TRỊ DANH MỤC</span><h1>Quản lý sản phẩm</h1><p>Không gian tập trung cho các thiết bị được hỗ trợ.</p></div></div>
    <div className="mb-6 rounded-lg border border-[#dfd4c7] bg-[#eee8e1] p-4 text-sm leading-6 text-[#79644e]">{MOCK_AUTH_ENABLED ? 'Dữ liệu minh họa. Chức năng thêm, sửa, xóa sản phẩm sẽ được triển khai ở task quản lý sản phẩm.' : 'Khung quản lý sản phẩm đã sẵn sàng. Dữ liệu sẽ xuất hiện khi kết nối chức năng quản lý sản phẩm.'}</div>
    <div className="products-toolbar"><div className="input-wrap"><Search size={18} /><input aria-label="Tìm sản phẩm quản trị" placeholder="Tìm tên hoặc mã model…" value={search} onChange={e => setSearch(e.target.value)} /></div></div>
    {products.length ? <div className="overflow-x-auto rounded-xl border border-[#e6e1db] bg-[#fffdfa]"><table className="w-full min-w-[520px] text-left text-[15px]"><caption className="sr-only">Danh mục sản phẩm minh họa</caption><thead className="border-b border-[#e6e1db] bg-[#eee8e1] text-sm"><tr><th scope="col" className="px-5 py-4">Sản phẩm</th><th scope="col" className="px-5 py-4">Mã model</th><th scope="col" className="px-5 py-4">Nhóm thiết bị</th></tr></thead><tbody>{products.map(product => <tr key={product.model} className="border-b border-[#eee9e2] last:border-0"><td className="px-5 py-5 font-medium">{product.name}</td><td className="px-5 py-5 text-sm text-[#79644e]">{product.model}</td><td className="px-5 py-5">{product.category}</td></tr>)}</tbody></table></div> : <section className="empty-state"><Package size={32} /><h2>{search ? 'Không tìm thấy sản phẩm' : 'Chưa có dữ liệu sản phẩm'}</h2><p>{search ? 'Thử tên hoặc mã model khác.' : 'Danh mục sẽ được kết nối ở bước tiếp theo.'}</p></section>}
  </main>;
}
