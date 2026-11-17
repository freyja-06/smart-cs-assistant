import '../../pages/Tickets.css';
import { useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { LoaderCircle, Ticket } from 'lucide-react';
import { ticketsApi, ticketError } from '../../services/tickets';
import { useAuthStore } from '../../store/authStore';
import type { SuggestedAction } from '../../types/chat';
import type { SupportTicket } from '../../types/ticket';

export default function TicketConfirmation({ suggestion, conversationId, messageId, disabled }: {
  suggestion: SuggestedAction; conversationId: string | null; messageId: string; disabled: boolean;
}) {
  const user = useAuthStore(state => state.user);
  const client = useQueryClient();
  const key = ['ticket-confirmation', user?.id, conversationId, messageId];
  const [created, setCreated] = useState<SupportTicket | undefined>(() => client.getQueryData(key));
  const [model, setModel] = useState(suggestion.payload.product_model);
  const [code, setCode] = useState(suggestion.payload.error_code ?? '');
  const [subject, setSubject] = useState(suggestion.payload.issue_summary ?? suggestion.payload.issue_description ?? '');
  const [description, setDescription] = useState(suggestion.payload.issue_summary ?? suggestion.payload.issue_description ?? '');

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const lock = useRef(false);
  async function submit() {
    if (lock.current || created || disabled || !conversationId || user?.role !== 'user') return;
    if (!model.trim() || !subject.trim() || !description.trim()) { setError('Vui lòng điền model, tiêu đề và mô tả vấn đề.'); return; }
    lock.current = true; setBusy(true); setError('');
    try {
      const ticket = await ticketsApi.confirm({
        conversation_id: conversationId, product_model: model.trim(), error_code: code.trim() || undefined,
        subject: subject.trim(), description: description.trim(), mcp_tool_logs: suggestion.payload.mcp_tool_logs ?? [],
      });
      client.setQueryData(key, ticket);
      setCreated(ticket);
      void client.invalidateQueries({ queryKey: ['tickets', user.id] });
    } catch (cause) { setError(ticketError(cause)); }
    finally { lock.current = false; setBusy(false); }
  }
  return <section className="chat-ticket-card" aria-label="Xác nhận phiếu hỗ trợ">
    <header><Ticket size={22} /><h3>Đề xuất hỗ trợ kỹ thuật</h3></header>
    {created ? <p role="status">Đã tạo phiếu hỗ trợ #{created.ticketCode || created.id} · {created.subject}</p> : <form onSubmit={event => { event.preventDefault(); void submit(); }}>
      <p>Xem lại và chỉnh sửa thông tin trước khi gửi phiếu.</p>
      <fieldset disabled={busy || disabled}>
        <label>Model thiết bị<input required value={model} onChange={event => setModel(event.target.value)} /></label>
        <label>Mã lỗi (nếu có)<input value={code} onChange={event => setCode(event.target.value)} /></label>
        <label>Tiêu đề<input required value={subject} onChange={event => setSubject(event.target.value)} /></label>
        <label>Mô tả vấn đề<textarea required rows={3} value={description} onChange={event => setDescription(event.target.value)} /></label>
      </fieldset>
      {suggestion.payload.mcp_tool_logs != null && <details><summary>Thông tin tra cứu của trợ lý</summary><pre>{JSON.stringify(suggestion.payload.mcp_tool_logs, null, 2)}</pre></details>}
      {user?.role !== 'user' && <p className="message-note">Chỉ tài khoản khách hàng được gửi phiếu hỗ trợ.</p>}
      {disabled && <p className="message-note">Chờ câu trả lời hoàn tất và đồng bộ trước khi gửi phiếu.</p>}
      {!conversationId && <p className="message-note">Chưa có mã cuộc trò chuyện để gửi phiếu.</p>}
      {error && <p role="alert" className="form-error">{error}</p>}
      <button type="submit" className="primary-button" disabled={busy || disabled || !conversationId || user?.role !== 'user' || !model.trim() || !subject.trim() || !description.trim()}>
        {busy ? <><LoaderCircle size={18} className="animate-spin" /> Đang gửi…</> : 'Gửi phiếu hỗ trợ'}
      </button>
    </form>}
  </section>;
}
