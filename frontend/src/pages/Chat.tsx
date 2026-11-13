import ChatExtras from '../components/ChatExtras';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent, KeyboardEvent } from 'react';
import { ArrowDown, ArrowUp, BookOpen, MessageSquareText, Plus, ShieldCheck, Square, Wrench, X } from 'lucide-react';
import { useAuthStore } from '../store/authStore';
import { useChatStore } from '../store/chatStore';
import { getMessages, streamConversation, metadataFromEvent, type Conversation } from '../services/conversations';
import { useQueryClient } from '@tanstack/react-query';
import ChatSidebar from '../components/chat/ChatSidebar';
import { MOCK_CHAT_ENABLED } from '../lib/chatMode';
import type { ChatViewMessage, ChatMetadata } from '../types/chat';
import './Chat.css';

const EMPTY_MESSAGES: ChatViewMessage[] = [];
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
  const client = useQueryClient();
  const activeConversationId = useChatStore(state => state.activeConversations[owner] ?? null);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [historyFailed, setHistoryFailed] = useState(false);
  const historyRequest = useRef<AbortController | null>(null);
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
    if (!useChatStore.getState().activeConversations[owner]) useChatStore.getState().selectConversation(owner, null);
    return () => {
      mounted.current = false; historyRequest.current?.abort();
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
    if (!question || question.length > MAX_LENGTH || request.current || historyRequest.current || historyFailed) return;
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
    const metadata: ChatMetadata = {};
    let complete = false;
    try {
      for await (const event of streamConversation(question, activeConversationId, controller.signal)) {
        if (controller.signal.aborted || !mounted.current) break;
        if (event.event === 'conversation_meta') {
          const conversationId = event.data.conversation_id;
          if (typeof conversationId !== 'string') throw new Error('Máy chủ trả về mã hội thoại không hợp lệ.');
          const row = { id: conversationId, title: String(event.data.title ?? question.slice(0, 50)) };
          updateStore(() => useChatStore.getState().setConversationId(owner, conversationId));
          await client.cancelQueries({ queryKey: ['conversations', owner] });
          client.setQueryData<Conversation[]>(['conversations', owner], rows => [row, ...(rows ?? []).filter(item => item.id !== row.id)]);
        } else if (event.event === 'token' && typeof event.data.content === 'string') {
          const content = event.data.content;
          updateStore(() => useChatStore.getState().appendToken(owner, id, content));
        } else if (event.event === 'error') {
          throw new Error(String(event.data.message ?? 'Không thể nhận câu trả lời.'));
        } else if (event.event === 'done') {
          complete = true;
          break;
        } else Object.assign(metadata, metadataFromEvent(event));
      }
      if (!controller.signal.aborted) {
        if (!complete) throw new Error('Kết nối bị ngắt trước khi hoàn tất. Vui lòng thử lại.');
        updateStore(() => useChatStore.getState().finish(owner, id, 'complete', metadata));
      }    } catch (cause) {
      if (!controller.signal.aborted && mounted.current) {
        updateStore(() => useChatStore.getState().finish(owner, id, 'error'));
        setError(cause instanceof Error ? cause.message : 'Chưa thể nhận câu trả lời. Vui lòng gửi lại câu hỏi.');
      }
    } finally {
      if (request.current?.id === id) {
        request.current = null;
        if (mounted.current) {
          setBusy(false); input.current?.focus();
          void client.invalidateQueries({ queryKey: ['conversations', owner] });
          void client.invalidateQueries({ queryKey: ['conversation-messages', owner] });
        }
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
  async function selectConversation(conversationId: string | null) {
    if (request.current) return;
    historyRequest.current?.abort();
    const controller = new AbortController();
    historyRequest.current = controller;
    updateStore(() => useChatStore.getState().selectConversation(owner, conversationId));
    setDraft(''); setError(''); setHistoryFailed(false);
    follow.current = true; setAtBottom(true);
    if (!conversationId) { historyRequest.current = null; setLoadingHistory(false); input.current?.focus(); return; }
    setLoadingHistory(true);
    try {
      const history = await getMessages(conversationId, controller.signal);
      if (!controller.signal.aborted && mounted.current) updateStore(() => useChatStore.getState().selectConversation(owner, conversationId, history));
    } catch {
      if (!controller.signal.aborted && mounted.current) { setHistoryFailed(true); setError('Không tải được lịch sử. Hãy thử tải lại trước khi gửi tin nhắn.'); }
    } finally {
      if (historyRequest.current === controller) { historyRequest.current = null; if (mounted.current) setLoadingHistory(false); }
    }
  }  function submit(event: FormEvent) { event.preventDefault(); void send(draft); }
  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void send(draft);
    }
  }
  return <div className="chat-portal"><ChatSidebar owner={owner} busy={busy || loadingHistory} onSelect={id => void selectConversation(id)} /><main className="chat-page">
    <header className="chat-heading">
      <div className="chat-heading-title"><span className="chat-agent-icon"><MessageSquareText size={23} /></span><div><h1>Trợ lý Smart CS</h1><p><span className="status-dot" /> {MOCK_CHAT_ENABLED ? 'Sẵn sàng trò chuyện · Bản demo' : 'Hỗ trợ khách hàng'}</p></div></div>

    </header>

    <div className="chat-scroll" ref={scrollArea} onScroll={() => {
      const area = scrollArea.current;
      if (!area) return;
      follow.current = area.scrollHeight - area.scrollTop - area.clientHeight < 90;
      setAtBottom(follow.current);
    }}>
      {loadingHistory ? <p role="status" className="chat-history-notice">Đang tải lịch sử…</p> : historyFailed ? <div className="chat-history-notice"><p>Không tải được lịch sử hội thoại.</p><button onClick={() => void selectConversation(activeConversationId)}>Thử lại</button></div> : isEmpty ? <section className="chat-welcome">
        <div className="chat-welcome-symbol"><MessageSquareText size={38} strokeWidth={1.4} /><span><Plus size={13} /></span></div>
        <span className="section-kicker">LẮNG NGHE. THẤU HIỂU. ĐỒNG HÀNH.</span>
        <h2>Thiết bị của bạn<br /><span>đang gặp vấn đề gì?</span></h2>
        <p>Chào {name}. Hãy kể mình nghe về thiết bị,<br className="desktop-break" /> mã lỗi hoặc điều bạn cần hỗ trợ.</p>
        <div className="chat-prompts">{prompts.map(({ icon: Icon, title, text }) => <button key={title} onClick={() => void send(text)} disabled={busy || loadingHistory || historyFailed}><Icon size={23} strokeWidth={1.5} /><strong>{title}</strong><span>Bắt đầu hỏi <ArrowUp size={14} /></span></button>)}</div>
      </section> : <div className="chat-messages" role="log" aria-label="Nội dung cuộc trò chuyện" aria-live="off">
        <div className="chat-session-label"><span /> Cuộc trò chuyện hiện tại <span /></div>
        {messages.map(message => <article key={message.id} className={`chat-message message-${message.role}`}>
          <span className="message-avatar" aria-hidden="true">{message.role === 'assistant' ? <MessageSquareText size={20} /> : name.charAt(0).toUpperCase()}</span>
          <div className="message-body">
            <div className="message-author"><strong>{message.role === 'assistant' ? 'Smart CS Assistant' : 'Bạn'}</strong>{message.role === 'assistant' && MOCK_CHAT_ENABLED && <span className="subtle-badge">DEMO</span>}<time dateTime={message.createdAt}>{new Date(message.createdAt).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}</time></div>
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

      {storageWarning && <p className="chat-storage-note" role="status">Trình duyệt không lưu được lịch sử demo. Bạn vẫn có thể trò chuyện trong phiên hiện tại.</p>}
      {error && <div className="chat-error" role="alert"><span>{error}</span><button className="icon-button" aria-label="Đóng thông báo lỗi" onClick={() => setError('')}><X size={16} /></button></div>}
      <form className="chat-composer" onSubmit={submit}>
        <label className="sr-only" htmlFor="chat-question">Câu hỏi của bạn</label>
        <textarea ref={input} id="chat-question" placeholder={busy ? 'Bạn có thể soạn câu hỏi tiếp theo…' : 'Nhập câu hỏi, ví dụ: Máy giặt của tôi đang báo lỗi E10…'} value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={onKeyDown} rows={2} maxLength={MAX_LENGTH} disabled={loadingHistory || historyFailed} aria-describedby="chat-input-hint" />
        <div className="chat-composer-bottom"><span id="chat-input-hint">Enter để gửi · Shift + Enter xuống dòng</span><div><span className="chat-char-count">{draft.length}/{MAX_LENGTH}</span>{busy ? <button type="button" className="chat-send is-stop" onClick={stop} aria-label="Dừng trả lời" title="Dừng trả lời"><Square size={17} fill="currentColor" /></button> : <button type="submit" className="chat-send" disabled={!draft.trim() || loadingHistory || historyFailed} aria-label="Gửi câu hỏi" title="Gửi câu hỏi"><ArrowUp size={21} /></button>}</div></div>
      </form>
      <p className="chat-footnote" role="status" aria-live="polite">{busy ? 'Trợ lý đang soạn câu trả lời…' : MOCK_CHAT_ENABLED ? 'Chế độ demo · Lịch sử hội thoại giữ trong phiên ứng dụng.' : 'Lịch sử hội thoại được lưu trên máy chủ.'}</p>
    </div>
  </main></div>;
}
