import TicketConfirmation from './chat/TicketConfirmation';
import { useEffect, useRef, useState, useId } from 'react';
import { AlertTriangle, FileText, Ticket, X } from 'lucide-react';
import type { ChatViewMessage } from '../types/chat';

type Citation = NonNullable<ChatViewMessage['citations']>[number];
function SourceDialog({ citation, onClose }: { citation: Citation; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const element = dialog.current;
    element?.showModal();
    return () => { element?.close(); previous?.focus(); };
  }, []);
  return <dialog ref={dialog} className="chat-source-dialog" aria-labelledby={title} onCancel={event => { event.preventDefault(); onClose(); }}>
    <header><div><span className="section-kicker">NGUỒN TRÍCH DẪN</span><h2 id={title}>{citation.section_title || 'Nội dung tài liệu'}</h2></div><button autoFocus type="button" className="icon-button" aria-label="Đóng nguồn trích dẫn" onClick={onClose}><X size={20} /></button></header>
    <p className="chat-source-file">{citation.file_name} · Trang {citation.page_number}</p>
    <p>Loại tài liệu: {citation.doc_type}</p>
    <blockquote>{citation.snippet || 'Chưa có đoạn trích cho nguồn này.'}</blockquote>
    <button className="secondary-button" type="button" onClick={onClose}>Đóng</button>
  </dialog>;
}
export default function ChatExtras({ message, demo = false, conversationId = null, busy = false }: { message: ChatViewMessage; demo?: boolean; conversationId?: string | null; busy?: boolean }) {
  const [source, setSource] = useState<Citation | null>(null);
  const [decision, setDecision] = useState<'idle' | 'confirmed' | 'dismissed'>('idle');
  const suggestion = message.suggested_action;
  if (message.role !== 'assistant') return null;
  return <div className="chat-extras">
    {message.safety_warning && <aside className="chat-safety" role="note" aria-label="Cảnh báo an toàn"><AlertTriangle size={23} aria-hidden="true" /><div><strong>Cảnh báo an toàn</strong><p>{message.safety_warning}</p></div></aside>}
    {!!message.citations?.length && <section className="chat-citations" aria-label="Nguồn tham khảo">
      <p>{demo ? 'Nguồn mẫu để thử giao diện · Chưa được đối chiếu tài liệu thật' : 'Nguồn tham khảo'}</p>
      <div>{message.citations.map((citation, index) => <button type="button" className="chat-citation-pill" key={index} onClick={() => {
        // TODO: Mở modal xem trước PDF tại trang trích dẫn khi có API cung cấp file.
        setSource(citation);
      }}><FileText size={16} aria-hidden="true" /><span>{citation.file_name} · Trang {citation.page_number}</span></button>)}</div>
    </section>}
    {suggestion?.action === 'create_ticket' && !demo && <TicketConfirmation key={message.id} suggestion={suggestion} conversationId={message.conversationId ?? conversationId} messageId={message.id} disabled={busy || message.status !== 'complete' || !message.conversationId} />}
    {suggestion?.action === 'create_ticket' && demo && <section className="chat-ticket-card" aria-label="Đề xuất tạo phiếu hỗ trợ">
      <header><Ticket size={22} aria-hidden="true" /><h3>Đề xuất hỗ trợ kỹ thuật</h3></header>
      <p>Kiểm tra thông tin trước khi xác nhận tạo phiếu.</p>
      <dl><div><dt>Model thiết bị</dt><dd>{suggestion.payload.product_model || 'Chưa cung cấp'}</dd></div>
        {suggestion.payload.error_code && <div><dt>Mã lỗi</dt><dd>{suggestion.payload.error_code}</dd></div>}
        <div><dt>Vấn đề</dt><dd>{suggestion.payload.issue_description}</dd></div>
        {suggestion.payload.steps_already_tried && <div><dt>Đã thử</dt><dd>{suggestion.payload.steps_already_tried}</dd></div>}
      </dl>
      {decision === 'idle' ? <><p className="message-note">{demo ? 'Xác nhận trong demo chỉ mô phỏng thao tác, chưa tạo phiếu thật.' : 'Chức năng gửi phiếu đang chờ kết nối API.'}</p><div className="chat-ticket-actions"><button type="button" className="primary-button" disabled={!demo} onClick={() => setDecision('confirmed')}>Xác nhận tạo phiếu{demo ? ' (demo)' : ''}</button><button type="button" className="secondary-button" onClick={() => setDecision('dismissed')}>Để sau</button></div></> :
        <p role="status">{decision === 'confirmed' ? 'Đã xác nhận mô phỏng. Chưa tạo phiếu thật hoặc liên hệ kỹ thuật viên.' : 'Đã bỏ qua đề xuất. Chưa có phiếu nào được tạo.'}</p>}
    </section>}
    {source && <SourceDialog citation={source} onClose={() => setSource(null)} />}
  </div>;
}
