import { Link } from 'react-router-dom';
import { ArrowRight, Ticket } from 'lucide-react';
export default function MyTickets() {
  return <main className="dashboard"><div className="page-heading"><div><span className="section-kicker">YÊU CẦU CỦA BẠN</span><h1>Phiếu hỗ trợ của tôi</h1><p>Theo dõi tiến độ và trao đổi về vấn đề thiết bị của bạn.</p></div></div><section className="empty-state"><span className="empty-icon"><Ticket size={32} /></span><h2>Không gian theo dõi phiếu hỗ trợ</h2><p>Chức năng tạo và theo dõi phiếu sẽ có ở bước tiếp theo.<br />Bạn có thể trải nghiệm trò chuyện với trợ lý ngay bây giờ.</p><Link to="/chat" className="primary-button">Chat với trợ lý <ArrowRight size={17} /></Link></section></main>;
}
