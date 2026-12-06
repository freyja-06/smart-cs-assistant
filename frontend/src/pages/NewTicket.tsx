import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { getConversations } from '../services/chat';
import { ticketsApi, ticketError } from '../services/tickets';
import { useAuthStore } from '../store/authStore';
import { isTicketSession, ticketKeys, ticketListBackLink, type TicketIdentity } from '../lib/ticketQueries';
import { ticketFieldError, trimTicketFields, type TicketFields } from '../lib/ticketFields';
import type { CreateTicketInput } from '../types/ticket';
import TicketFormFields from '../components/TicketFormFields';
import './Tickets.css';

export default function NewTicket() {
  const user = useAuthStore(state => state.user);
  return user?.role === 'user' ? <NewTicketForm key={user.id} user={user} /> : null;
}

function NewTicketForm({ user }: { user: TicketIdentity }) {
  const navigate = useNavigate();
  const location = useLocation();
  const client = useQueryClient();
  const from = ticketListBackLink('/my-tickets', location.state);
  const [fields, setFields] = useState<TicketFields>({ subject: '', description: '' });
  const [conversationId, setConversationId] = useState('');
  const [error, setError] = useState('');
  const idempotencyKey = useRef<string | null>(null);
  const lock = useRef(false);
  const conversations = useQuery({
    queryKey: [...ticketKeys.root(user), 'own-conversations'],
    queryFn: async ({ signal }) => (await getConversations(signal)).filter(row => row.userId === user.id),
    retry: false,
  });
  const create = useMutation({
    mutationFn: ({ input, key, token }: { input: CreateTicketInput; key: string; token: string | null }) => {
      if (!isTicketSession(user, token)) throw new Error('Phiên đăng nhập đã thay đổi.');
      return ticketsApi.create(input, key);
    },
    onSuccess: (_ticket, { token }) => {
      if (isTicketSession(user, token)) void client.invalidateQueries({ queryKey: ticketKeys.list(user) });
    },
    onSettled: () => { lock.current = false; },
    retry: false,
  });
  function submit() {
    if (lock.current || create.isPending) return;
    const normalized = trimTicketFields(fields);
    const invalid = ticketFieldError(normalized);
    if (invalid) { setError(invalid); return; }
    if (conversationId && !conversations.data?.some(row => row.id === conversationId)) {
      setError('Cuộc trò chuyện đã chọn không còn khả dụng. Hãy chọn lại hoặc bỏ liên kết.'); return;
    }
    idempotencyKey.current ??= crypto.randomUUID();
    const token = useAuthStore.getState().token;
    lock.current = true; setError('');
    create.mutate({ input: { ...normalized, ...(conversationId ? { conversation_id: conversationId } : {}) }, key: idempotencyKey.current, token }, {
      onSuccess: ticket => {
        if (isTicketSession(user, token)) navigate(`/my-tickets/${encodeURIComponent(ticket.id)}`, { replace: true, state: { from } });
      },
    });
  }
  return <main className="dashboard tickets-page ticket-create-page">
    <Link className="ticket-back" to={from}>← Danh sách phiếu</Link>
    <div className="page-heading"><div><span className="section-kicker">YÊU CẦU CỦA BẠN</span><h1>Tạo phiếu thủ công</h1>
      <p>Tiêu đề và mô tả là bắt buộc. Các thông tin khác giúp bộ phận hỗ trợ hiểu vấn đề.</p></div>
    </div>
    <div className="ticket-create-layout"><section className="ticket-panel ticket-form-panel"><div className="ticket-section-heading"><span className="ticket-step">01</span><div><h2>Thông tin yêu cầu</h2><p>Mô tả rõ vấn đề để chúng tôi hỗ trợ bạn tốt hơn.</p></div></div><form onSubmit={event => { event.preventDefault(); submit(); }}>
      <TicketFormFields fields={fields} onChange={setFields} disabled={create.isPending} />
      <label>Gắn với cuộc trò chuyện (tùy chọn)
        <select name="conversation_id" value={conversationId} onChange={event => setConversationId(event.target.value)} disabled={create.isPending || conversations.isPending}>
          <option value="">Không gắn cuộc trò chuyện</option>
          {conversations.data?.map(row => <option key={row.id} value={row.id}>{row.title}</option>)}
        </select>
      </label>
      {conversations.isPending && <p role="status">Đang tải hội thoại…</p>}
      {conversations.isError && <p>Không tải được hội thoại. Bạn vẫn có thể gửi phiếu không kèm liên kết. <button type="button" onClick={() => void conversations.refetch()}>Tải lại</button></p>}
      {(error || create.isError) && <p role="alert" className="form-error">{error || ticketError(create.error)}</p>}
      <button type="submit" className="primary-button" disabled={create.isPending || !fields.subject.trim() || !fields.description.trim()}>
        {create.isPending ? 'Đang gửi…' : 'Gửi phiếu hỗ trợ'}
      </button>
    </form></section><aside className="ticket-guide"><span className="section-kicker">LUÔN SẴN SÀNG HỖ TRỢ</span><h2>Một yêu cầu rõ ràng.<br />Hỗ trợ dễ dàng hơn.</h2><p>Bổ sung thông tin bạn biết. Bạn không cần điền model hoặc mã lỗi nếu chưa xác định được.</p><ol><li><strong>Mô tả hiện tượng</strong><span>Thiết bị gặp vấn đề gì và bắt đầu từ khi nào?</span></li><li><strong>Ghi lại cách đã thử</strong><span>Giúp nhân viên tiếp tục hỗ trợ mà không hỏi lại.</span></li><li><strong>Theo dõi phản hồi</strong><span>Mở chi tiết phiếu để trao đổi với bộ phận hỗ trợ.</span></li></ol><Link to="/chat">Trao đổi với trợ lý AI →</Link></aside></div>
  </main>;
}
