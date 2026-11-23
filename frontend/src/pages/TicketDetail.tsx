import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useParams } from 'react-router-dom';
import { ticketsApi, ticketError } from '../services/tickets';
import { useAuthStore } from '../store/authStore';
import { isTicketSession, ticketKeys, ticketListBackLink, ticketPolling, ticketStatusLabels, type TicketIdentity } from '../lib/ticketQueries';
import { ticketLimits } from '../lib/ticketFields';
import type { TicketDetail as TicketDetailData, TicketStatus } from '../types/ticket';
import TicketPagination from '../components/TicketPagination';
import './Tickets.css';

const nextStatus = { open: 'in_progress', in_progress: 'closed', closed: null } as const;
const messageLimit = 20;

export default function TicketDetail() {
  const { id } = useParams();
  const user = useAuthStore(state => state.user);
  return id && user ? <TicketWorkspace key={JSON.stringify([user.id, user.role, id])} user={user} id={id} /> : null;
}

function TicketWorkspace({ user, id }: { user: TicketIdentity; id: string }) {
  const client = useQueryClient();
  const location = useLocation();
  const admin = user.role === 'admin';
  const from = ticketListBackLink(admin ? '/admin/tickets' : '/my-tickets', location.state);
  const [page, setPage] = useState(1);
  const [content, setContent] = useState('');
  const lock = useRef(false);
  const detailKey = ticketKeys.detail(user, id);
  const messagesKey = ticketKeys.messages(user, id);
  const detail = useQuery({ queryKey: detailKey, queryFn: ({ signal }) => ticketsApi.getById(id, signal), ...ticketPolling });
  const messages = useQuery({
    queryKey: [...messagesKey, page, messageLimit], queryFn: ({ signal }) => ticketsApi.getMessages(id, { page, limit: messageLimit }, signal),
    enabled: detail.isSuccess,
    ...ticketPolling,
  });
  const reply = useMutation({
    mutationFn: ({ text, token }: { text: string; token: string | null }) => {
      if (!isTicketSession(user, token)) throw new Error('Phiên đăng nhập đã thay đổi.');
      return ticketsApi.addMessage(id, text);
    },
    onSuccess: (_message, { token }) => {
      if (!isTicketSession(user, token)) return;
      setContent('');
      setPage(1);
      void client.invalidateQueries({ queryKey: messagesKey });
      void client.invalidateQueries({ queryKey: ticketKeys.list(user) });
      void client.invalidateQueries({ queryKey: detailKey });
    },
    onError: (_error, { token }) => { if (isTicketSession(user, token)) void client.invalidateQueries({ queryKey: detailKey }); },
    onSettled: () => { lock.current = false; },
    retry: false,
  });
  const transition = useMutation({
    mutationFn: ({ status, token }: { status: TicketStatus; token: string | null }) => {
      if (!isTicketSession(user, token)) throw new Error('Phiên đăng nhập đã thay đổi.');
      return ticketsApi.updateStatus(id, status);
    },
    onSuccess: async (updated, { token }) => {
      if (!isTicketSession(user, token)) return;
      await client.cancelQueries({ queryKey: detailKey });
      if (!isTicketSession(user, token)) return;
      client.setQueryData<TicketDetailData>(detailKey, current => current && { ...current, ...updated, description: current.description });
      void client.invalidateQueries({ queryKey: detailKey });
      void client.invalidateQueries({ queryKey: ticketKeys.list(user) });
    },
    onError: (_error, { token }) => { if (isTicketSession(user, token)) void client.invalidateQueries({ queryKey: detailKey }); },
    onSettled: () => { lock.current = false; },
    retry: false,
  });
  const ticket = detail.isSuccess ? detail.data : null;
  const busy = reply.isPending || transition.isPending;
  function sendReply() {
    const text = content.trim();
    if (lock.current || busy || !ticket || ticket.status === 'closed' || !text || text.length > ticketLimits.message) return;
    lock.current = true;
    transition.reset();
    reply.mutate({ text, token: useAuthStore.getState().token });
  }
  function advanceStatus() {
    if (!admin || lock.current || busy || !ticket) return;
    const status = nextStatus[ticket.status];
    if (!status) return;
    lock.current = true;
    transition.mutate({ status, token: useAuthStore.getState().token });
  }
  return <main className="dashboard tickets-page ticket-detail-page">
    <Link className="ticket-back" to={from}>← Danh sách phiếu</Link>
    {detail.isPending && <p role="status">Đang tải phiếu hỗ trợ…</p>}
    {detail.isError && <div className="ticket-notice"><p role="alert" className="form-error">{ticketError(detail.error)}</p>
      <button type="button" className="secondary-button" disabled={detail.isFetching} onClick={() => void detail.refetch()}>Thử lại</button>
    </div>}
    {ticket && <>
      <div className="page-heading">
        <div><span className="section-kicker">PHIẾU #{ticket.ticketCode || ticket.id}</span><h1>{ticket.subject}</h1>
          <p><span className={`ticket-status ticket-status-${ticket.status}`}>{ticketStatusLabels[ticket.status]}</span> · <TicketTime value={ticket.createdAt} /></p>
        </div>
        {admin && ticket.status !== 'closed' && <button type="button" className="primary-button" disabled={busy} onClick={advanceStatus}>
          {transition.isPending ? 'Đang cập nhật…' : `Chuyển sang ${ticketStatusLabels[nextStatus[ticket.status]]}`}
        </button>}
      </div>
      {transition.isError && <p role="alert" className="form-error">{ticketError(transition.error)}</p>}
      <section className="ticket-panel ticket-description"><h2>Nội dung yêu cầu</h2><p className="ticket-text">{ticket.description}</p>
        <dl><div><dt>Model thiết bị</dt><dd>{ticket.productModel || '—'}</dd></div><div><dt>Mã lỗi</dt><dd>{ticket.errorCode || '—'}</dd></div>
          {admin && <div><dt>Khách hàng</dt><dd>{ticket.userId ?? '—'}</dd></div>}
          <div><dt>Nguồn</dt><dd>{ticket.createdByAi ? 'Đề xuất từ trợ lý' : 'Tạo thủ công'}</dd></div>
          {ticket.updatedAt && <div><dt>Cập nhật</dt><dd><TicketTime value={ticket.updatedAt} /></dd></div>}
        </dl>
      </section>
      <section className="ticket-panel ticket-thread" aria-label="Trao đổi về phiếu">
        <h2>Trao đổi</h2>
        {messages.isPending && <p role="status">Đang tải tin nhắn…</p>}
        {messages.isError && <div className="ticket-notice"><p role="alert" className="form-error">{ticketError(messages.error)}</p>
          <button type="button" className="secondary-button" disabled={messages.isFetching} onClick={() => void messages.refetch()}>Tải lại tin nhắn</button>
        </div>}
        {messages.isSuccess && <>
          {messages.data.data.length === 0 && <p>{page === 1 ? 'Chưa có tin nhắn trao đổi.' : 'Không có tin nhắn trên trang này.'}</p>}
          <ol className="ticket-messages">{messages.data.data.map(message => <li className={`ticket-message ticket-message-${message.sender}`} key={message.id}>
            <header><strong>{message.senderUserId === user.id ? 'Bạn' : message.sender === 'admin' ? 'Nhân viên hỗ trợ' : 'Khách hàng'}</strong><TicketTime value={message.createdAt} /></header>
            <p className="ticket-text">{message.content}</p>
          </li>)}</ol>
          <TicketPagination page={page} limit={messageLimit} total={messages.data.total} onChange={setPage} thread />
        </>}
        {ticket.status === 'closed' ? <p>Phiếu đã đóng và chỉ được xem.</p> : <form onSubmit={event => { event.preventDefault(); sendReply(); }}>
          <label>Phản hồi<textarea name="content" required maxLength={ticketLimits.message} rows={3} value={content} onChange={event => setContent(event.target.value)} disabled={busy} /></label>
          <button type="submit" className="primary-button" disabled={busy || !content.trim()}>{reply.isPending ? 'Đang gửi…' : 'Gửi phản hồi'}</button>
        </form>}
        {reply.isError && <p role="alert" className="form-error">{ticketError(reply.error)}</p>}
      </section>
    </>}
  </main>;
}

function TicketTime({ value }: { value: string }) {
  return Number.isNaN(Date.parse(value)) ? <>—</> : <time dateTime={value}>{new Date(value).toLocaleString('vi-VN')}</time>;
}
