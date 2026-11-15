/** REST DTOs mirror NestJS ConversationsModule (camelCase, sender). */
export interface Conversation {
  id: string;
  userId: string;
  title: string;
  status: 'active' | 'closed';
  productId: string | null;
  createdAt: string;
  updatedAt: string;
}
export interface Citation {
  file_name: string;
  page_number: number;
  doc_type: string;
  section_title?: string | null;
  snippet?: string | null;
}
export interface SuggestedAction {
  action: 'create_ticket';
  payload: {
    product_model: string;
    error_code?: string | null;
    issue_description?: string;
    issue_summary?: string;
    mcp_tool_logs?: unknown[] | null;
    steps_already_tried?: string | null;
  };
}
/** SSE/UI metadata; REST exposes these as individual camelCase fields. */
export interface ChatMessageMetadata {
  citations?: Citation[];
  safety_warning?: string | null;
  suggested_action?: SuggestedAction | null;
}
export interface ChatMessage {
  id: string;
  conversationId: string;
  sender: 'user' | 'assistant';
  content: string;
  citations: Record<string, unknown>[];
  safetyWarning: string | null;
  suggestedAction: Record<string, unknown> | null;
  createdAt: string;
}
/** Local rendering state is deliberately separate from the REST DTO. */
export type ChatMessageStatus = 'complete' | 'streaming' | 'stopped' | 'error';
export interface ChatViewMessage extends ChatMessageMetadata {
  id: string;
  conversationId?: string;
  role: 'user' | 'assistant';
  content: string;
  status: ChatMessageStatus;
  createdAt: string;
}
export interface ChatTurn { role: 'user' | 'assistant'; content: string }
export type ChatMetadata = ChatMessageMetadata;
export interface ConversationMetaPayload { conversation_id: string; title: string }
export interface TokenPayload { content: string }
export interface CitationPayload { citations: Citation[] }
export interface SafetyWarningPayload { safety_warning: string | null }
export type SuggestedActionPayload = SuggestedAction;
export interface DonePayload { status: 'completed' }
export interface ErrorPayload { message: string; code?: string }
export interface ChatEventPayloads {
  conversation_meta: ConversationMetaPayload;
  token: TokenPayload;
  citation: CitationPayload;
  safety_warning: SafetyWarningPayload;
  suggested_action: SuggestedActionPayload;
  done: DonePayload;
  error: ErrorPayload;
}
export type ChatStreamEvent = { [K in keyof ChatEventPayloads]: { event: K; data: ChatEventPayloads[K] } }[keyof ChatEventPayloads];
type Callback<T> = (data: T) => void | Promise<void>;
export interface StreamChatOptions {
  signal?: AbortSignal;
  abortController?: AbortController;
  onConversationMeta?: Callback<ConversationMetaPayload>;
  onToken?: Callback<TokenPayload>;
  onCitation?: Callback<CitationPayload>;
  onSafetyWarning?: Callback<SafetyWarningPayload>;
  onSuggestedAction?: Callback<SuggestedActionPayload>;
  onDone?: Callback<DonePayload>;
  onError?: Callback<Error>;
}
export interface ChatStreamRequest { conversation_id: string | null; message: string }
