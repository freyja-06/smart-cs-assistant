import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ticketsApi, ticketError } from '../services/tickets';
import { useAuthStore } from '../store/authStore';
import './Tickets.css';
const labels: Record<string, string> = { open: 'Mới tạo', in_progress: 'Đang xử lý', closed: 'Đã đóng', resolved: 'Đã giải quyết' };
export default function MyTickets() {
  const user = useAuthStore(state => state.user);
  const query = useQuery({ queryKey: ['tickets', user?.id], queryFn: ({ signal }) => ticketsApi.getAll(signal), enabled: !!user, retry: false });
  return <main className="dashboard tickets-page">
    <div className="page-heading"><div><span className="section-kicker">YÊU CẦU CỦA BẠN</span><h1>Phiếu hỗ trợ của tôi</h1><p>Theo dõi các yêu cầu hỗ trợ đã gửi.</p></div><button className="secondary-button" disabled={query.isFetching} onClick={() => void query.refetch()}>Làm mới</button></div>
    {query.isPending && <p role="status">Đang tải phiếu hỗ trợ…</p>}
    {query.isError && <p role="alert">{ticketError(query.error)} Bấm Làm mới để thử lại.</p>}
    {query.data && !query.data.data.length && <section className="empty-state"><h2>Chưa có phiếu hỗ trợ</h2><p>Bạn có thể bắt đầu từ cuộc trò chuyện với trợ lý.</p><Link to="/chat" className="primary-button">Chat với trợ lý</Link></section>}
    {!!query.data?.data.length && <div className="tickets-table"><table><caption>{query.data.total} phiếu hỗ trợ</caption><thead><tr><th>Mã phiếu</th><th>Tiêu đề</th><th>Trạng thái</th><th>Thời gian tạo</th></tr></thead><tbody>
      {query.data.data.map(ticket => <tr key={ticket.id}><td>#{ticket.ticketCode || ticket.id}</td><td>{ticket.subject}</td><td><span className="subtle-badge">{labels[ticket.status] ?? ticket.status}</span></td><td>{Number.isNaN(Date.parse(ticket.createdAt)) ? '—' : <time dateTime={ticket.createdAt}>{new Date(ticket.createdAt).toLocaleString('vi-VN')}</time>}</td></tr>)}
    </tbody></table></div>}
  </main>;
}
