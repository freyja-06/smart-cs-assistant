import { Ticket } from 'lucide-react';
export default function AdminTickets() {
  return <main className="dashboard"><div className="page-heading"><div><span className="section-kicker">CHĂM SÓC KHÁCH HÀNG</span><h1>Quản lý phiếu hỗ trợ</h1><p>Theo dõi yêu cầu và phối hợp giải quyết vấn đề của khách hàng.</p></div></div><section className="empty-state"><span className="empty-icon"><Ticket size={32} /></span><h2>Khung xử lý phiếu đã sẵn sàng</h2><p>Danh sách yêu cầu, cập nhật trạng thái và trao đổi với khách hàng<br />sẽ được kết nối trong task quản lý ticket.</p></section></main>;
}
