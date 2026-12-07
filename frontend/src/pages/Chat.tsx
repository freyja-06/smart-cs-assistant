import ChatMarkdown from '../components/ChatMarkdown';
import ChatExtras from '../components/ChatExtras';
import { memo, useEffect, useRef, useState } from 'react';
import type { FormEvent, KeyboardEvent } from 'react';
import { ArrowDown, ArrowUp, BookOpen, MessageSquareText, PanelLeftClose, PanelLeftOpen, Plus, ShieldCheck, Square, Wrench, X } from 'lucide-react';
import { useAuthStore } from '../store/authStore';
import { useChatStore } from '../store/chatStore';
import { getMessages, type Conversation } from '../services/conversations';
import { useQueryClient } from '@tanstack/react-query';
import ChatSidebar from '../components/chat/ChatSidebar';
import { streamChatMessage } from '../services/chat';
import { createStreamSmoother, type StreamSmoother } from '../lib/streamSmoother';
import type { ChatViewMessage, ChatMetadata, ChatMessageStatus } from '../types/chat';
import './Chat.css';

const EMPTY_MESSAGES: ChatViewMessage[] = [];
const MAX_LENGTH = 2000;
const prompts = [
  { icon: Wrench, title: 'Thiết bị đang báo lỗi', text: 'Máy giặt của tôi đang báo lỗi E10, cần cung cấp thông tin gì?' },
  { icon: ShieldCheck, title: 'Tìm hiểu bảo hành', text: 'Tôi muốn kiểm tra chính sách bảo hành cho thiết bị.' },
  { icon: BookOpen, title: 'Hướng dẫn sử dụng', text: 'Tôi muốn tìm hướng dẫn sử dụng nồi chiên không dầu.' },
];

interface ChatMessageItemProps {
  message: ChatViewMessage;
  content: string;
  userInitial: string;
  extrasBusy: boolean;
}

const ChatMessageItem = memo(function ChatMessageItem({
  message,
  content,
  userInitial,
  extrasBusy,
}: ChatMessageItemProps) {
  return <article className={`chat-message message-${message.role}`}>
    <span className="message-avatar" aria-hidden="true">{message.role === 'assistant' ? <MessageSquareText size={20} /> : userInitial}</span>
    <div className="message-body">
      <div className="message-author"><strong>{message.role === 'assistant' ? 'Smart CS Assistant' : 'Bạn'}</strong><time dateTime={message.createdAt}>{new Date(message.createdAt).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}</time></div>
      <div className="message-bubble">{(content ? (message.role === 'assistant' ? <ChatMarkdown content={content} /> : content) : null) || (message.status === 'streaming' ? <span className="typing-indicator"><i /><i /><i /><span>Đang soạn câu trả lời</span></span> : message.status === 'error' ? 'Không thể tạo câu trả lời. Hãy thử gửi lại câu hỏi.' : 'Câu trả lời đã được dừng.')} {message.status === 'streaming' && content && <span className="stream-cursor" aria-hidden="true" />}</div>
      <ChatExtras message={message} busy={extrasBusy} />
      {message.status === 'stopped' && <span className="message-note">Đã dừng trả lời</span>}
      {message.status === 'error' && <span className="message-note">Gửi lại câu hỏi để thử lại.</span>}
    </div>
  </article>;
});

interface ActiveStreamRequest {
  controller: AbortController;
  id: string;
  smoother: StreamSmoother;
  committed: boolean;
}

export default function Chat() {
  const user = useAuthStore(state => state.user);
  return user ? <ChatWorkspace key={user.id} owner={user.id} name={user.full_name} /> : null;
}
function ChatWorkspace({ owner, name }: { owner: string; name: string }) {
  const messages = useChatStore(state => state.threads[owner] ?? EMPTY_MESSAGES);
  const [streamingDraft, setStreamingDraft] = useState<{ id: string; content: string } | null>(null);
  const [draft, setDraft] = useState('');
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [storageWarning, setStorageWarning] = useState(false);
  const client = useQueryClient();
  const activeConversationId = useChatStore(state => state.activeConversations[owner] ?? null);
  const [loadingHistory, setLoadingHistory] = useState(() => !!useChatStore.getState().activeConversations[owner]);
  const [historyFailed, setHistoryFailed] = useState(false);
  const historyRequest = useRef<AbortController | null>(null);
  const [atBottom, setAtBottom] = useState(true);
  const request = useRef<ActiveStreamRequest | null>(null);
  const mounted = useRef(true);
  const scrollArea = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const input = useRef<HTMLTextAreaElement>(null);
  const isEmpty = messages.length === 0;
  const userInitial = name.charAt(0).toUpperCase();

  // Interrupted navigation stops the stream; restored partial replies remain readable.
  useEffect(() => {
    mounted.current = true;
    const savedId = useChatStore.getState().activeConversations[owner] ?? null;
    const controller = new AbortController();
    historyRequest.current = controller;
    useChatStore.getState().selectConversation(owner, savedId);
    if (savedId) {
      getMessages(savedId, controller.signal).then(history => {
        if (!controller.signal.aborted && mounted.current) updateStore(() => useChatStore.getState().selectConversation(owner, savedId, history));
      }).catch(() => {
        if (!controller.signal.aborted && mounted.current) setHistoryFailed(true);
      }).finally(() => {
        if (historyRequest.current === controller) {
          historyRequest.current = null;
          if (mounted.current) setLoadingHistory(false);
        }
      });
    } else { historyRequest.current = null; }
    return () => {
      mounted.current = false; historyRequest.current?.abort();
      const active = request.current;
      if (active) {
        active.smoother.cancel();
        active.controller.abort();
        if (!active.committed) {
          active.committed = true;
          const partial = active.smoother.getDisplayed();
          try {
            if (partial) useChatStore.getState().appendToken(owner, active.id, partial);
            useChatStore.getState().finish(owner, active.id, 'stopped');
          } catch { /* Storage may be disabled. */ }
        }
      }
    };
  }, [owner]);
  useEffect(() => {
    if (!scrollArea.current || (!follow.current && messages.length > 0)) return;
    const frame = requestAnimationFrame(() => {
      if (!scrollArea.current || (!follow.current && messages.length > 0)) return;
      scrollArea.current.scrollTop = messages.length === 0 ? 0 : scrollArea.current.scrollHeight;
    });
    return () => cancelAnimationFrame(frame);
  }, [messages, streamingDraft, busy]);
  useEffect(() => {
    if (!input.current) return;
    input.current.style.height = 'auto';
    input.current.style.height = Math.min(input.current.scrollHeight, 150) + 'px';
  }, [draft]);

  function updateStore(action: () => void) {
    try { action(); } catch { if (mounted.current) setStorageWarning(true); }
  }
  function commitStream(active: ActiveStreamRequest, content: string, status: ChatMessageStatus) {
    if (active.committed) return;
    active.committed = true;
    updateStore(() => {
      if (content) useChatStore.getState().appendToken(owner, active.id, content);
      useChatStore.getState().finish(owner, active.id, status);
    });
    if (mounted.current) {
      setStreamingDraft(prev => (prev?.id === active.id ? null : prev));
    }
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
    const smoother = createStreamSmoother(displayed => {
      if (mounted.current && !controller.signal.aborted && request.current?.id === id) {
        setStreamingDraft({ id, content: displayed });
      }
    });
    const activeRequest: ActiveStreamRequest = { controller, id, smoother, committed: false };
    request.current = activeRequest;
    setStreamingDraft({ id, content: '' });
    setBusy(true);
    setDraft('');
    follow.current = true;
    setAtBottom(true);
    let conversationId = activeConversationId;
    const live = () => mounted.current && !controller.signal.aborted && request.current?.id === id;
    const applyMetadata = (metadata: ChatMetadata) => {
      if (live()) updateStore(() => useChatStore.getState().updateMetadata(owner, id, metadata));
    };
    try {
      const result = await streamChatMessage({ conversation_id: conversationId, message: question }, {
        signal: controller.signal,
        onConversationMeta: async data => {
          if (!live()) return;
          conversationId = data.conversation_id;
          updateStore(() => useChatStore.getState().setConversationId(owner, data.conversation_id));
          await client.cancelQueries({ queryKey: ['conversations', owner] });
          if (!live()) return;
          const row = { id: data.conversation_id, title: data.title };
          client.setQueryData<Conversation[]>(['conversations', owner], rows => [row, ...(rows ?? []).filter(item => item.id !== row.id)]);
        },
        onToken: data => { if (live()) smoother.push(data.content); },
        onCitation: data => applyMetadata({ citations: data.citations }),
        onSafetyWarning: data => applyMetadata({ safety_warning: data.safety_warning }),
        onSuggestedAction: data => applyMetadata({ suggested_action: data }),
        onDone: () => { if (live()) commitStream(activeRequest, smoother.flush(), 'complete'); },
      });
      if (result === 'completed' && conversationId && live()) {
        try {
          const history = await getMessages(conversationId, controller.signal);
          if (live()) updateStore(() => useChatStore.getState().selectConversation(owner, conversationId, history));
        } catch {
          if (live()) setError('Câu trả lời đã lưu, nhưng chưa tải lại được lịch sử. Chọn lại cuộc trò chuyện để đồng bộ.');
        }
      } else if (result === 'aborted') {
        smoother.cancel();
        commitStream(activeRequest, smoother.getDisplayed(), 'stopped');
      }
    } catch (cause) {
      if (live()) {
        commitStream(activeRequest, smoother.flush(), 'error');
        setError(cause instanceof Error ? cause.message : 'Chưa thể nhận câu trả lời. Vui lòng gửi lại câu hỏi.');
      } else {
        smoother.cancel();
      }
    } finally {
      smoother.cancel();
      if (request.current?.id === id) {
        request.current = null;
        if (mounted.current) {
          setStreamingDraft(prev => (prev?.id === id ? null : prev));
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
    active.smoother.cancel();
    const partial = active.smoother.getDisplayed();
    active.controller.abort();
    commitStream(active, partial, 'stopped');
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
  return <div className="chat-portal"><div id="chat-conversations-panel" className="chat-conversations-panel" hidden={!sidebarOpen}><ChatSidebar owner={owner} busy={busy || loadingHistory} onSelect={id => void selectConversation(id)} /></div><main className="chat-page">
    <header className="chat-heading">
      <div className="chat-heading-title"><button type="button" className="chat-sidebar-toggle" aria-controls="chat-conversations-panel" aria-expanded={sidebarOpen} aria-label={sidebarOpen ? 'Thu gọn danh sách hội thoại' : 'Mở danh sách hội thoại'} title={sidebarOpen ? 'Thu gọn danh sách hội thoại' : 'Mở danh sách hội thoại'} onClick={() => setSidebarOpen(open => !open)}>{sidebarOpen ? <PanelLeftClose size={21} aria-hidden="true" /> : <PanelLeftOpen size={21} aria-hidden="true" />}</button><span className="chat-agent-icon"><MessageSquareText size={23} /></span><div><h1>Trợ lý Smart CS</h1><p><span className="status-dot" /> Hỗ trợ khách hàng</p></div></div>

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
        {messages.map(message => <ChatMessageItem
          key={message.id}
          message={message}
          content={streamingDraft && streamingDraft.id === message.id ? streamingDraft.content : message.content}
          userInitial={userInitial}
          extrasBusy={message.suggested_action ? (busy || loadingHistory) : false}
        />)}
      </div>}
    </div>
    <div className="chat-compose-area">
      {!atBottom && <button className="chat-jump" onClick={() => { follow.current = true; setAtBottom(true); scrollArea.current?.scrollTo({ top: scrollArea.current.scrollHeight, behavior: 'smooth' }); }}><ArrowDown size={16} /> Tin nhắn mới nhất</button>}

      {storageWarning && <p className="chat-storage-note" role="status">Trình duyệt không lưu được phiên đang chọn. Lịch sử chính thức được tải từ máy chủ.</p>}
      {error && <div className="chat-error" role="alert"><span>{error}</span><button className="icon-button" aria-label="Đóng thông báo lỗi" onClick={() => setError('')}><X size={16} /></button></div>}
      <form className="chat-composer" onSubmit={submit}>
        <label className="sr-only" htmlFor="chat-question">Câu hỏi của bạn</label>
        <textarea ref={input} id="chat-question" placeholder={busy ? 'Trợ lý đang trả lời…' : 'Nhập câu hỏi, ví dụ: Máy giặt của tôi đang báo lỗi E10…'} value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={onKeyDown} rows={2} maxLength={MAX_LENGTH} disabled={busy || loadingHistory || historyFailed} aria-describedby="chat-input-hint" />
        <div className="chat-composer-bottom"><span id="chat-input-hint">Enter để gửi · Shift + Enter xuống dòng</span><div><span className="chat-char-count">{draft.length}/{MAX_LENGTH}</span>{busy ? <button type="button" className="chat-send is-stop" onClick={stop} aria-label="Dừng trả lời" title="Dừng trả lời"><Square size={17} fill="currentColor" /></button> : <button type="submit" className="chat-send" disabled={!draft.trim() || loadingHistory || historyFailed} aria-label="Gửi câu hỏi" title="Gửi câu hỏi"><ArrowUp size={21} /></button>}</div></div>
      </form>
      <p className="chat-footnote" role="status" aria-live="polite">{busy ? 'Trợ lý đang soạn câu trả lời…' : 'Lịch sử hội thoại được lưu trên máy chủ.'}</p>
    </div>
  </main></div>;
}
