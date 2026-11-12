import { api } from '../lib/api';
import { MOCK_CHAT_ENABLED } from '../lib/chatMode';
import { useAuthStore } from '../store/authStore';
import { streamChatReply, buildMockMetadata } from './chat';
import type { ChatMessage, ChatMetadata } from '../types/chat';
export interface Conversation { id: string; title: string }
export interface StreamEvent { event: string; data: Record<string, unknown> }
const demos = new Map<string, { list: Conversation[]; messages: Record<string, ChatMessage[]> }>();
function demo() {
  const owner = useAuthStore.getState().user?.id ?? 'guest';
  if (!demos.has(owner)) demos.set(owner, { list: [], messages: {} });
  return demos.get(owner)!;
}
type WireMessage = ChatMessage & { created_at?: string; safetyWarning?: string | null; suggestedAction?: ChatMessage['suggested_action'] };
export function normalizeMessages(rows: WireMessage[]): ChatMessage[] {
  return rows.map(row => ({ ...row, createdAt: row.createdAt ?? row.created_at ?? '', status: 'complete' as const,
    safety_warning: row.safety_warning ?? row.safetyWarning, suggested_action: row.suggested_action ?? row.suggestedAction,
  })).sort((a, b) => Date.parse(a.createdAt) - Date.parse(b.createdAt));
}
export async function getConversations(signal?: AbortSignal): Promise<Conversation[]> {
  if (MOCK_CHAT_ENABLED) return [...demo().list];
  const { data } = await api.get('/conversations', { signal });
  return Array.isArray(data) ? data : data.data;
}
export async function getMessages(id: string, signal?: AbortSignal): Promise<ChatMessage[]> {
  if (MOCK_CHAT_ENABLED) return [...(demo().messages[id] ?? [])];
  const { data } = await api.get('/conversations/' + encodeURIComponent(id) + '/messages', { signal });
  return normalizeMessages(Array.isArray(data) ? data : data.data);
}
export async function renameConversation(id: string, title: string): Promise<void> {
  if (MOCK_CHAT_ENABLED) { demo().list = demo().list.map(row => row.id === id ? { ...row, title } : row); return; }
  await api.patch('/conversations/' + encodeURIComponent(id), { title });
}
export async function deleteConversation(id: string): Promise<void> {
  if (MOCK_CHAT_ENABLED) { demo().list = demo().list.filter(row => row.id !== id); delete demo().messages[id]; return; }
  await api.delete('/conversations/' + encodeURIComponent(id));
}
export async function* readEvents(body: ReadableStream<Uint8Array>, signal: AbortSignal): AsyncGenerator<StreamEvent> {
  const reader = body.getReader(); const decoder = new TextDecoder(); let buffer = '';
  const abort = () => { void reader.cancel(); };
  signal.addEventListener('abort', abort, { once: true });
  try {
    while (!signal.aborted) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      buffer = buffer.replace(/\r\n/g, '\n');
      let end: number;
      while ((end = buffer.indexOf('\n\n')) !== -1) {
        const block = buffer.slice(0, end); buffer = buffer.slice(end + 2);
        const lines = block.split('\n');
        const event = lines.find(line => line.startsWith('event:'))?.slice(6).trim() ?? 'message';
        const raw = lines.filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n');
        if (raw && raw !== '[DONE]') yield { event, data: JSON.parse(raw) };
      }
      if (done) break;
    }
  } finally { signal.removeEventListener('abort', abort); await reader.cancel().catch(() => {}); reader.releaseLock(); }
}
export async function* streamConversation(message: string, conversationId: string | null, signal: AbortSignal): AsyncGenerator<StreamEvent> {
  if (MOCK_CHAT_ENABLED) {
    const db = demo(); const id = conversationId ?? crypto.randomUUID();
    if (!conversationId) {
      const row = { id, title: message.slice(0, 50) }; db.list.unshift(row); db.messages[id] = [];
      yield { event: 'conversation_meta', data: { conversation_id: id, title: row.title } };
    }
    const createdAt = new Date().toISOString();
    db.messages[id].push({ id: crypto.randomUUID(), role: 'user', content: message, status: 'complete', createdAt });
    const history = db.messages[id].map(({ role, content }) => ({ role, content }));
    let content = '';
    for await (const token of streamChatReply(history, signal)) { content += token; yield { event: 'token', data: { content: token } }; }
    const metadata = buildMockMetadata(history);
    yield { event: 'metadata', data: metadata as Record<string, unknown> };
    db.messages[id].push({ id: crypto.randomUUID(), role: 'assistant', content, status: 'complete', createdAt, ...metadata });
    db.list = [...db.list.filter(row => row.id === id), ...db.list.filter(row => row.id !== id)];
    yield { event: 'done', data: {} }; return;
  }
  const token = useAuthStore.getState().token;
  const response = await fetch((api.defaults.baseURL ?? '').replace(/\/$/, '') + '/chat/stream', {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...(token ? { Authorization: 'Bearer ' + token } : {}) },
    body: JSON.stringify({ conversation_id: conversationId, message }),
  });
  if (response.status === 401 && useAuthStore.getState().token === token) useAuthStore.getState().logout();
  if (!response.ok || !response.body) throw new Error('Không thể kết nối chat (' + response.status + '). Vui lòng thử lại.');
  yield* readEvents(response.body, signal);
}
export function metadataFromEvent(event: StreamEvent): ChatMetadata {
  const data = event.data;
  if (event.event === 'metadata') return data as ChatMetadata;
  if (event.event === 'citation') return { citations: data.citations as ChatMessage['citations'] };
  if (event.event === 'safety_warning') return { safety_warning: data.safety_warning as string };
  if (event.event === 'suggested_action') return { suggested_action: (data.suggested_action ?? data) as ChatMessage['suggested_action'] };
  return {};
}
