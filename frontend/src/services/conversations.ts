import { api } from '../lib/api';
import { useAuthStore } from '../store/authStore';
import type { ChatMessage, ChatMetadata } from '../types/chat';

export interface Conversation { id: string; title: string }
export interface StreamEvent { event: string; data: Record<string, unknown> }

type WireMessage = ChatMessage & { created_at?: string; safetyWarning?: string | null; suggestedAction?: ChatMessage['suggested_action'] };

export function normalizeMessages(rows: WireMessage[]): ChatMessage[] {
  return rows.map(row => ({ ...row, createdAt: row.createdAt ?? row.created_at ?? '', status: 'complete' as const,
    safety_warning: row.safety_warning ?? row.safetyWarning, suggested_action: row.suggested_action ?? row.suggestedAction,
  })).sort((a, b) => Date.parse(a.createdAt) - Date.parse(b.createdAt));
}

export async function getConversations(signal?: AbortSignal): Promise<Conversation[]> {
  const { data } = await api.get('/conversations', { signal });
  return Array.isArray(data) ? data : data.data;
}

export async function getMessages(id: string, signal?: AbortSignal): Promise<ChatMessage[]> {
  const { data } = await api.get('/conversations/' + encodeURIComponent(id) + '/messages', { signal });
  return normalizeMessages(Array.isArray(data) ? data : data.data);
}

export async function renameConversation(id: string, title: string): Promise<void> {
  await api.patch('/conversations/' + encodeURIComponent(id), { title });
}

export async function deleteConversation(id: string): Promise<void> {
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
