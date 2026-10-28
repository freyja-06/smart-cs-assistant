export type ChatMessageStatus = 'complete' | 'streaming' | 'stopped' | 'error';
export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  status: ChatMessageStatus;
  createdAt: string;
}
export interface ChatTurn { role: 'user' | 'assistant'; content: string }
