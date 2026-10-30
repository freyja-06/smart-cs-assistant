import { FileText } from 'lucide-react';
export default function AdminDocuments() {
  return <main className="dashboard"><div className="page-heading"><div><span className="section-kicker">QUẢN TRỊ TRI THỨC</span><h1>Kho tài liệu</h1><p>Hướng dẫn sử dụng và chính sách bảo hành theo từng sản phẩm.</p></div></div><section className="empty-state"><span className="empty-icon"><FileText size={32} /></span><h2>Khung quản lý tài liệu đã sẵn sàng</h2><p>Chức năng tải PDF/DOCX, danh sách tài liệu và tiến độ xử lý<br />sẽ được kết nối trong task quản trị kho tri thức.</p></section></main>;
}
