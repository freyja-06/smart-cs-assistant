import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import type { ChatViewMessage, ChatMessageStatus, ChatMetadata } from '../types/chat';

const MAX_MESSAGES = 100;
interface ChatState {
  threads: Record<string, ChatViewMessage[]>;
  activeConversations: Record<string, string | null>;
  selectConversation: (owner: string, id: string | null, messages?: ChatViewMessage[]) => void;
  setConversationId: (owner: string, id: string) => void;
  startTurn: (owner: string, question: string) => string;
  appendToken: (owner: string, id: string, content: string) => void;
  updateMetadata: (owner: string, id: string, metadata: ChatMetadata) => void;
  finish: (owner: string, id: string, status: ChatMessageStatus, metadata?: ChatMetadata) => void;
  clear: (owner: string) => void;
}
const isMessage = (value: unknown): value is ChatViewMessage => {
  if (!value || typeof value !== 'object') return false;
  const item = value as Partial<ChatViewMessage>;
  return typeof item.id === 'string' && typeof item.content === 'string' &&
    typeof item.createdAt === 'string' && ['user', 'assistant'].includes(item.role ?? '') &&
    ['complete', 'streaming', 'stopped', 'error'].includes(item.status ?? '');
};
export const useChatStore = create<ChatState>()(persist((set) => ({
  threads: {},
  activeConversations: {},
  selectConversation: (owner, id, messages = []) => set(state => ({ activeConversations: { ...state.activeConversations, [owner]: id }, threads: { ...state.threads, [owner]: messages } })),
  setConversationId: (owner, id) => set(state => ({ activeConversations: { ...state.activeConversations, [owner]: id } })),
  startTurn: (owner, question) => {
    const id = crypto.randomUUID();
    const createdAt = new Date().toISOString();
    set(state => ({
      threads: { ...state.threads, [owner]: [
        ...(state.threads[owner] ?? []).slice(-(MAX_MESSAGES - 2)),
        { id: crypto.randomUUID(), role: 'user', content: question, status: 'complete', createdAt },
        { id, role: 'assistant', content: '', status: 'streaming', createdAt },
      ] },
    }));
    return id;
  },
  appendToken: (owner, id, content) => set(state => ({
    threads: { ...state.threads, [owner]: (state.threads[owner] ?? []).map(message =>
      message.id === id && message.status === 'streaming'
        ? { ...message, content: message.content + content } : message) },
  })),
  updateMetadata: (owner, id, metadata) => set(state => ({
    threads: { ...state.threads, [owner]: (state.threads[owner] ?? []).map(message =>
      message.id === id && message.status === 'streaming' ? { ...message, ...metadata } : message) },
  })),
  finish: (owner, id, status, metadata = {}) => set(state => ({
    threads: { ...state.threads, [owner]: (state.threads[owner] ?? []).map(message =>
      message.id === id && message.status === 'streaming' ? { ...message, ...metadata, status } : message) },
  })),
  clear: owner => set(state => ({ threads: { ...state.threads, [owner]: [] } })),
}), {
  name: 'smart-cs-mock-chat',
  storage: createJSONStorage(() => sessionStorage),
  partialize: state => ({ threads: state.threads, activeConversations: state.activeConversations }),
  merge: (saved, current) => {
    const raw = (saved as { threads?: unknown } | undefined)?.threads;
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return current;
    const threads: Record<string, ChatViewMessage[]> = {};
    for (const [owner, messages] of Object.entries(raw)) {
      if (!Array.isArray(messages)) continue;
      threads[owner] = messages.filter(isMessage).slice(-MAX_MESSAGES).map(message =>
        message.status === 'streaming' ? { ...message, status: 'stopped' } : message);
    }
    const ids = (saved as { activeConversations?: unknown })?.activeConversations;
    const activeConversations: Record<string, string | null> = {};
    if (ids && typeof ids === 'object' && !Array.isArray(ids)) {
      for (const [owner, id] of Object.entries(ids)) if (id === null || typeof id === 'string') activeConversations[owner] = id;
    }
    return { ...current, threads, activeConversations };
  },
}));
