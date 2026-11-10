import ChatExtras from '../components/ChatExtras';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent, KeyboardEvent } from 'react';
import { ArrowDown, ArrowUp, BookOpen, MessageSquareText, Plus, ShieldCheck, Square, Wrench, X } from 'lucide-react';
import { useAuthStore } from '../store/authStore';
import { useChatStore } from '../store/chatStore';
import { streamChatReply, buildMockMetadata } from '../services/chat';
import { MOCK_CHAT_ENABLED } from '../lib/chatMode';
import type { ChatMessage } from '../types/chat';
import './Chat.css';

const EMPTY_MESSAGES: ChatMessage[] = [];
const MAX_LENGTH = 2000;
const prompts = [
  { icon: Wrench, title: 'Thiết bị đang báo lỗi', text: 'Máy giặt của tôi đang báo lỗi E10, cần cung cấp thông tin gì?' },
  { icon: ShieldCheck, title: 'Tìm hiểu bảo hành', text: 'Tôi muốn kiểm tra chính sách bảo hành cho thiết bị.' },
  { icon: BookOpen, title: 'Hướng dẫn sử dụng', text: 'Tôi muốn tìm hướng dẫn sử dụng nồi chiên không dầu.' },
];
export default function Chat() {
  const user = useAuthStore(state => state.user);
  return user ? <ChatWorkspace key={user.id} owner={user.id} name={user.full_name} /> : null;
}
function ChatWorkspace({ owner, name }: { owner: string; name: string }) {
  const messages = useChatStore(state => state.threads[owner] ?? EMPTY_MESSAGES);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [storageWarning, setStorageWarning] = useState(false);
  const [showClear, setShowClear] = useState(false);
  const [atBottom, setAtBottom] = useState(true);
  const request = useRef<{ controller: AbortController; id: string } | null>(null);
  const mounted = useRef(true);
  const scrollArea = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const input = useRef<HTMLTextAreaElement>(null);
  const isEmpty = messages.length === 0;

  // Interrupted navigation stops the stream; restored partial replies remain readable.
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      const active = request.current;
      if (active) {
        active.controller.abort();
        try { useChatStore.getState().finish(owner, active.id, 'stopped'); } catch { /* Storage may be disabled. */ }
      }
    };
  }, [owner]);
  useEffect(() => {
    if (scrollArea.current && (follow.current || messages.length === 0)) scrollArea.current.scrollTop = messages.length === 0 ? 0 : scrollArea.current.scrollHeight;
  }, [messages, busy]);
  useEffect(() => {
    if (!input.current) return;
    input.current.style.height = 'auto';
    input.current.style.height = Math.min(input.current.scrollHeight, 150) + 'px';
  }, [draft]);

  function updateStore(action: () => void) {
    try { action(); } catch { if (mounted.current) setStorageWarning(true); }
  }
  async function send(text: string) {
    const question = text.trim();
    if (!question || question.length > MAX_LENGTH || request.current || !MOCK_CHAT_ENABLED) return;
    setError('');
    let id: string;
    try { id = useChatStore.getState().startTurn(owner, question); }
    catch {
      // Zustand updates memory before persistence; recover the generated reply id.
      const latest = useChatStore.getState().threads[owner]?.at(-1);
      if (!latest || latest.role !== 'assistant') { setError('Chưa thể gửi tin nhắn. Bạn vui lòng thử lại.'); return; }
      id = latest.id;
      setStorageWarning(true);
    }
    const controller = new AbortController();
    request.current = { controller, id };
    setBusy(true);
    setDraft('');
    follow.current = true;
    setAtBottom(true);
    const history = useChatStore.getState().threads[owner].filter(message => message.id !== id).map(({ role, content }) => ({ role, content }));
    try {
      for await (const token of streamChatReply(history, controller.signal)) {
        if (controller.signal.aborted || !mounted.current) break;
        updateStore(() => useChatStore.getState().appendToken(owner, id, token));
      }
      if (!controller.signal.aborted) updateStore(() => useChatStore.getState().finish(owner, id, 'complete', buildMockMetadata(history)));
    } catch (cause) {
      if (!controller.signal.aborted && mounted.current) {
        updateStore(() => useChatStore.getState().finish(owner, id, 'error'));
        setError(cause instanceof Error ? cause.message : 'Chưa thể nhận câu trả lời. Vui lòng gửi lại câu hỏi.');
      }
    } finally {
      if (request.current?.id === id) {
        request.current = null;
        if (mounted.current) { setBusy(false); input.current?.focus(); }
      }
    }
  }
  function stop() {
    const active = request.current;
    if (!active) return;
    active.controller.abort();
    updateStore(() => useChatStore.getState().finish(owner, active.id, 'stopped'));
    // Keep the lock until the generator's finally block finishes.
  }
  function newConversation() {
    stop();
    updateStore(() => useChatStore.getState().clear(owner));
    setShowClear(false);
    setDraft('');
    setError('');
    follow.current = true;
    setAtBottom(true);
    input.current?.focus();
  }
  function submit(event: FormEvent) { event.preventDefault(); void send(draft); }
  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void send(draft);
    }
  }
  return <main className="chat-page">
    <header className="chat-heading">
      <div className="chat-heading-title"><span className="chat-agent-icon"><MessageSquareText size={23} /></span><div><h1>Trợ lý Smart CS</h1><p><span className="status-dot" /> {MOCK_CHAT_ENABLED ? 'Sẵn sàng trò chuyện · Bản demo' : 'Chưa kết nối dịch vụ AI'}</p></div></div>
      <button className="secondary-button new-chat-button" aria-label="Cuộc trò chuyện mới" title="Cuộc trò chuyện mới" onClick={() => isEmpty ? input.current?.focus() : setShowClear(true)}><Plus size={18} /><span>Cuộc trò chuyện mới</span></button>
    </header>
    {showClear && <section className="chat-reset-notice" aria-label="Xác nhận cuộc trò chuyện mới"><div><strong>Bắt đầu cuộc trò chuyện mới?</strong><p>Nội dung demo hiện tại sẽ được xóa khỏi tab này.</p></div><button className="secondary-button" onClick={() => setShowClear(false)}>Giữ lại</button><button className="primary-button" onClick={newConversation}>Bắt đầu mới</button></section>}
    <div className="chat-scroll" ref={scrollArea} onScroll={() => {
      const area = scrollArea.current;
      if (!area) return;
      follow.current = area.scrollHeight - area.scrollTop - area.clientHeight < 90;
      setAtBottom(follow.current);
    }}>
      {isEmpty ? <section className="chat-welcome">
        <div className="chat-welcome-symbol"><MessageSquareText size={38} strokeWidth={1.4} /><span><Plus size={13} /></span></div>
        <span className="section-kicker">LẮNG NGHE. THẤU HIỂU. ĐỒNG HÀNH.</span>
        <h2>Thiết bị của bạn<br /><span>đang gặp vấn đề gì?</span></h2>
        <p>Chào {name}. Hãy kể mình nghe về thiết bị,<br className="desktop-break" /> mã lỗi hoặc điều bạn cần hỗ trợ.</p>
        <div className="chat-prompts">{prompts.map(({ icon: Icon, title, text }) => <button key={title} onClick={() => void send(text)} disabled={busy || !MOCK_CHAT_ENABLED}><Icon size={23} strokeWidth={1.5} /><strong>{title}</strong><span>Bắt đầu hỏi <ArrowUp size={14} /></span></button>)}</div>
      </section> : <div className="chat-messages" role="log" aria-label="Nội dung cuộc trò chuyện" aria-live="off">
        <div className="chat-session-label"><span /> Cuộc trò chuyện hiện tại <span /></div>
        {messages.map(message => <article key={message.id} className={`chat-message message-${message.role}`}>
          <span className="message-avatar" aria-hidden="true">{message.role === 'assistant' ? <MessageSquareText size={20} /> : name.charAt(0).toUpperCase()}</span>
          <div className="message-body">
            <div className="message-author"><strong>{message.role === 'assistant' ? 'Smart CS Assistant' : 'Bạn'}</strong>{message.role === 'assistant' && <span className="subtle-badge">DEMO</span>}<time dateTime={message.createdAt}>{new Date(message.createdAt).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}</time></div>
            <div className="message-bubble">{message.content || (message.status === 'streaming' ? <span className="typing-indicator"><i /><i /><i /><span>Đang soạn câu trả lời</span></span> : message.status === 'error' ? 'Không thể tạo câu trả lời. Hãy thử gửi lại câu hỏi.' : 'Câu trả lời đã được dừng.')} {message.status === 'streaming' && message.content && <span className="stream-cursor" aria-hidden="true" />}</div>
            <ChatExtras message={message} demo={MOCK_CHAT_ENABLED} />
            {message.status === 'stopped' && <span className="message-note">Đã dừng trả lời</span>}
            {message.status === 'error' && <span className="message-note">Gửi lại câu hỏi để thử lại.</span>}
          </div>
        </article>)}
      </div>}
    </div>
    <div className="chat-compose-area">
      {!atBottom && <button className="chat-jump" onClick={() => { follow.current = true; setAtBottom(true); scrollArea.current?.scrollTo({ top: scrollArea.current.scrollHeight, behavior: 'smooth' }); }}><ArrowDown size={16} /> Tin nhắn mới nhất</button>}
      {!MOCK_CHAT_ENABLED && <p className="form-error" role="status">Chat thật chưa được triển khai. Bật Mock Auth trong môi trường development để dùng bản demo.</p>}
      {storageWarning && <p className="chat-storage-note" role="status">Trình duyệt không lưu được lịch sử demo. Bạn vẫn có thể trò chuyện trong phiên hiện tại.</p>}
      {error && <div className="chat-error" role="alert"><span>{error}</span><button className="icon-button" aria-label="Đóng thông báo lỗi" onClick={() => setError('')}><X size={16} /></button></div>}
      <form className="chat-composer" onSubmit={submit}>
        <label className="sr-only" htmlFor="chat-question">Câu hỏi của bạn</label>
        <textarea ref={input} id="chat-question" placeholder={busy ? 'Bạn có thể soạn câu hỏi tiếp theo…' : 'Nhập câu hỏi, ví dụ: Máy giặt của tôi đang báo lỗi E10…'} value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={onKeyDown} rows={2} maxLength={MAX_LENGTH} disabled={!MOCK_CHAT_ENABLED} aria-describedby="chat-input-hint" />
        <div className="chat-composer-bottom"><span id="chat-input-hint">Enter để gửi · Shift + Enter xuống dòng</span><div><span className="chat-char-count">{draft.length}/{MAX_LENGTH}</span>{busy ? <button type="button" className="chat-send is-stop" onClick={stop} aria-label="Dừng trả lời" title="Dừng trả lời"><Square size={17} fill="currentColor" /></button> : <button type="submit" className="chat-send" disabled={!draft.trim() || !MOCK_CHAT_ENABLED} aria-label="Gửi câu hỏi" title="Gửi câu hỏi"><ArrowUp size={21} /></button>}</div></div>
      </form>
      <p className="chat-footnote" role="status" aria-live="polite">{busy ? 'Trợ lý đang soạn câu trả lời mô phỏng…' : 'Lịch sử demo lưu trong tab này, tối đa 50 lượt hỏi đáp.'}</p>
    </div>
  </main>;
}
