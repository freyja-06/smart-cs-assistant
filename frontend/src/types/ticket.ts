export type TicketStatus = 'open' | 'in_progress' | 'closed';

export interface ConfirmTicketInput {
  proposal_id: string;
  subject: string;
  description: string;
  product_model?: string;
  error_code?: string;
  steps_already_tried?: string;
}

export interface CreateTicketInput {
  subject: string;
  description: string;
  product_model?: string;
  error_code?: string;
  steps_already_tried?: string;
  conversation_id?: string;
}

export interface SupportTicket {
  id: string;
  ticketCode?: string;
  conversationId?: string | null;
  userId?: string;
  subject: string;
  status: TicketStatus;
  productModel?: string | null;
  errorCode?: string | null;
  createdAt: string;
  updatedAt?: string;
  createdByAi?: boolean;
}

export interface TicketDetail extends SupportTicket {
  description: string;
}

export interface TicketMessage {
  id: string;
  sender: 'user' | 'admin';
  senderUserId: string | null;
  content: string;
  createdAt: string;
}

export interface TicketMessagePage { data: TicketMessage[]; total: number }
export interface TicketList { data: SupportTicket[]; total: number }
export interface TicketListParams { status?: TicketStatus; page?: number; limit?: number }
