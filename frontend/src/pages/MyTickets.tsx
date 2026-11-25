import { useQuery } from '@tanstack/react-query';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { ticketsApi, ticketError } from '../services/tickets';
import { useAuthStore } from '../store/authStore';
import { ticketKeys, ticketPolling, ticketStatusLabels } from '../lib/ticketQueries';
import type { TicketStatus } from '../types/ticket';
import TicketPagination from '../components/TicketPagination';
import './Tickets.css';

const statuses: TicketStatus[] = ['open', 'in_progress', 'closed'];
const limits = [10, 20, 50];

export default function MyTickets() { return <TicketListPage />; }

export function TicketListPage() {
  const user = useAuthStore(state => state.user);
  const location = useLocation();
  const [search, setSearch] = useSearchParams();
  const status = statuses.find(value => value === search.get('status'));
  const rawPage = Number(search.get('page') ?? 1);
  const page = Number.isSafeInteger(rawPage) && rawPage > 0 && rawPage <= 2_147_483_647 ? rawPage : 1;
  const limit = limits.find(value => value === Number(search.get('limit'))) ?? 20;
  const query = useQuery({
    queryKey: user ? [...ticketKeys.list(user), status ?? 'all', page, limit] : ['tickets-disabled'],
    queryFn: ({ signal }) => ticketsApi.getAll(status || page > 1 || limit !== 20 ? { status, page, limit } : undefined, signal),
    enabled: !!user,
    ...ticketPolling,
  });
  if (!user) return null;
  const admin = user.role === 'admin';
  const base = admin ? '/admin/tickets' : '/my-tickets';
  const from = location.pathname + location.search;
  function update(name: 'status' | 'page' | 'limit', value: string) {
    const next = new URLSearchParams(search);
    if (value) next.set(name, value); else next.delete(name);
    if (name !== 'page') next.delete('page');
    setSearch(next);
  }
  return <main className="dashboard tickets-page">
    <div className="page-heading">
      <div><span className="section-kicker">{admin ? 'CHĂM SÓC KHÁCH HÀNG' : 'YÊU CẦU CỦA BẠN'}</span>
        <h1>{admin ? 'Quản lý phiếu hỗ trợ' : 'Phiếu hỗ trợ của tôi'}</h1>
        <p>{admin ? 'Tiếp nhận và trao đổi với khách hàng.' : 'Theo dõi và trao đổi về các yêu cầu hỗ trợ đã gửi.'}</p>
      </div>
      <div className="ticket-actions">
        {!admin && <Link className="primary-button" to="/my-tickets/new" state={{ from }}>Tạo phiếu thủ công</Link>}
        <button type="button" className="secondary-button" disabled={query.isFetching} onClick={() => void query.refetch()}>Làm mới</button>
      </div>
    </div>
    <div className="ticket-filters">
      <label>Trạng thái<select name="status" value={status ?? ''} onChange={event => update('status', event.target.value)}>
        <option value="">Tất cả</option>{statuses.map(value => <option key={value} value={value}>{ticketStatusLabels[value]}</option>)}
      </select></label>
      <label>Số phiếu mỗi trang<select name="limit" value={limit} onChange={event => update('limit', event.target.value)}>
        {limits.map(value => <option key={value} value={value}>{value}</option>)}
      </select></label>
    </div>
    {query.isPending && <p role="status">Đang tải phiếu hỗ trợ…</p>}
    {query.isError && <p role="alert" className="form-error">{ticketError(query.error)} Bấm Làm mới để thử lại.</p>}
    {query.isSuccess && <>
      {query.data.data.length === 0 ? <section className="empty-state">
        <h2>{status || page > 1 ? 'Không có phiếu trên trang này' : 'Chưa có phiếu hỗ trợ'}</h2>
        {!admin && !status && page === 1 && <p>Bạn có thể tạo phiếu thủ công hoặc bắt đầu từ <Link to="/chat">cuộc trò chuyện với trợ lý</Link>.</p>}
      </section> : <div className="tickets-table"><table>
        <caption>{query.data.total} phiếu hỗ trợ</caption>
        <thead><tr><th>Mã phiếu</th><th>Tiêu đề</th>{admin && <th>Khách hàng</th>}<th>Trạng thái</th><th>Thời gian tạo</th></tr></thead>
        <tbody>{query.data.data.map(ticket => <tr key={ticket.id}>
          <td><Link to={`${base}/${encodeURIComponent(ticket.id)}`} state={{ from }}>#{ticket.ticketCode || ticket.id}</Link></td>
          <td>{ticket.subject}</td>{admin && <td>{ticket.userId ?? '—'}</td>}
          <td><span className={`ticket-status ticket-status-${ticket.status}`}>{ticketStatusLabels[ticket.status]}</span></td>
          <td>{Number.isNaN(Date.parse(ticket.createdAt)) ? '—' : <time dateTime={ticket.createdAt}>{new Date(ticket.createdAt).toLocaleString('vi-VN')}</time>}</td>
        </tr>)}</tbody>
      </table></div>}
      <TicketPagination page={page} limit={limit} total={query.data.total} onChange={next => update('page', String(next))} />
    </>}
  </main>;
}
