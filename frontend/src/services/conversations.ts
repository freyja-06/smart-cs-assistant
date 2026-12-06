/** Compatibility adapter for the existing Sidebar/Chat. Transport lives in chat.ts. */
import * as chat from './chat';
import type { ChatMessage, ChatViewMessage, ChatMetadata } from '../types/chat';
export type Conversation = Pick<import('../types/chat').Conversation, 'id' | 'title'>;
export interface StreamEvent { event: string; data: Record<string, unknown> }
export { readEvents } from './chatSse';
export function normalizeMessages(rows: ChatMessage[]): ChatViewMessage[] {
  return rows.map(chat.toChatViewMessage);
}
export async function getConversations(signal?: AbortSignal): Promise<Conversation[]> {
  return chat.getConversations(signal);
}
export async function getMessages(id: string, signal?: AbortSignal): Promise<ChatViewMessage[]> {
  return normalizeMessages(await chat.getMessages(id, signal));
}
export async function renameConversation(id: string, title: string): Promise<void> { await chat.renameConversation(id, title); }
export async function deleteConversation(id: string): Promise<void> { await chat.deleteConversation(id); }
export async function* streamConversation(message: string, id: string | null, signal: AbortSignal): AsyncGenerator<StreamEvent> {
  for await (const event of chat.streamConversation(message, id, signal)) yield { event: event.event, data: { ...event.data } };
}
export function metadataFromEvent(event: StreamEvent): ChatMetadata {
  if (event.event === 'citation') return { citations: event.data.citations as ChatMetadata['citations'] };
  if (event.event === 'safety_warning') return { safety_warning: event.data.safety_warning as string | null };
  if (event.event === 'suggested_action') return { suggested_action: event.data as unknown as ChatMetadata['suggested_action'] };
  return {};
}
