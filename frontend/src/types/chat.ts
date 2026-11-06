export type ChatMessageStatus = 'complete' | 'streaming' | 'stopped' | 'error';
export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  status: ChatMessageStatus;
  createdAt: string;
  citations?: Array<{ file_name: string; page_number: number; doc_type: string; section_title?: string; snippet?: string }>;
  safety_warning?: string | null;
  suggested_action?: { action: 'create_ticket'; payload: { product_model: string; error_code?: string; issue_description: string; steps_already_tried?: string } } | null;
}
export interface ChatTurn { role: 'user' | 'assistant'; content: string }

export type ChatMetadata = Pick<ChatMessage, 'citations' | 'safety_warning' | 'suggested_action'>;
