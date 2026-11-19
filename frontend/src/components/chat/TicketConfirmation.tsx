import '../../pages/Tickets.css';
import { useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { LoaderCircle, Ticket } from 'lucide-react';
import { ticketsApi, ticketError } from '../../services/tickets';
import { useAuthStore } from '../../store/authStore';
import { ticketKeys } from '../../lib/ticketQueries';
import { isProposalId, ticketFieldError, trimTicketFields } from '../../lib/ticketFields';
import type { SuggestedAction } from '../../types/chat';
import type { SupportTicket } from '../../types/ticket';
import type { User } from '../../types/auth';
import TicketFormFields from '../TicketFormFields';

type Props = { suggestion: SuggestedAction; disabled: boolean };

export default function TicketConfirmation(props: Props) {
  const user = useAuthStore(state => state.user);
  return user && <ConfirmationForm key={JSON.stringify([user.id, user.role, props.suggestion.proposal_id])} user={user} {...props} />;
}

function ConfirmationForm({ user, suggestion, disabled }: Props & { user: User }) {
  const client = useQueryClient();
  const proposalId = isProposalId(suggestion.proposal_id) ? suggestion.proposal_id : null;
  const key = proposalId ? ticketKeys.confirmation(user, proposalId) : null;
  const [created, setCreated] = useState<SupportTicket | undefined>(() => key ? client.getQueryData(key) : undefined);
  const [fields, setFields] = useState(suggestion.payload);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const lock = useRef(false);
  const idempotencyKey = useRef<string | null>(null);
  async function submit() {
    if (lock.current || created || disabled || !proposalId || !key || user.role !== 'user') return;
    const input = trimTicketFields(fields);
    const invalid = ticketFieldError(input);
    if (invalid) { setError(invalid); return; }
    lock.current = true; setBusy(true); setError('');
    idempotencyKey.current ??= crypto.randomUUID();
    const token = useAuthStore.getState().token;
    try {
      const ticket = await ticketsApi.confirm({ proposal_id: proposalId, ...input }, idempotencyKey.current ?? undefined);
      if (useAuthStore.getState().token === token) {
        client.setQueryData(key, ticket);
        void client.invalidateQueries({ queryKey: ticketKeys.list(user) });
      }
      setCreated(ticket);
    } catch (cause) { setError(ticketError(cause)); }
    finally { lock.current = false; setBusy(false); }
  }
  return <section className="chat-ticket-card" aria-label="Xác nhận phiếu hỗ trợ">
    <header><Ticket size={22} aria-hidden="true" /><h3>Đề xuất hỗ trợ kỹ thuật</h3></header>
    {created ? <p role="status">Đã tạo phiếu hỗ trợ <Link to={`/my-tickets/${encodeURIComponent(created.id)}`}>#{created.ticketCode || created.id}</Link> · {created.subject}</p> : <form onSubmit={event => { event.preventDefault(); void submit(); }}>
      <p>{proposalId ? 'Xem lại và chỉnh sửa thông tin trước khi gửi phiếu.' : 'Đề xuất cũ chỉ được xem; không thể xác nhận trực tiếp vì thiếu mã đề xuất.'}</p>
      <TicketFormFields fields={fields} onChange={setFields} disabled={busy || disabled || !proposalId || user.role !== 'user'} />
      {user.role !== 'user' && <p className="message-note">Chỉ tài khoản khách hàng được gửi phiếu hỗ trợ.</p>}
      {proposalId && disabled && <p className="message-note">Chờ câu trả lời hoàn tất trước khi gửi phiếu.</p>}
      {!proposalId && user.role === 'user' && <Link to="/my-tickets/new">Tạo phiếu thủ công</Link>}
      {error && <p role="alert" className="form-error">{error}</p>}
      {proposalId && user.role === 'user' && <button type="submit" className="primary-button" disabled={busy || disabled || !fields.subject.trim() || !fields.description.trim()}>
        {busy ? <><LoaderCircle size={18} className="animate-spin" /> Đang gửi…</> : 'Gửi phiếu hỗ trợ'}
      </button>}
    </form>}
  </section>;
}
