/** Ticket wire fields from API_CONTRACT.md, section 6. */
export interface ConfirmTicketInput {
  conversation_id: string;
  product_model: string;
  error_code?: string;
  subject: string;
  description: string;
  mcp_tool_logs: unknown[];
}
export interface SupportTicket {
  id: string;
  ticketCode?: string;
  conversationId?: string | null;
  subject: string;
  status: string;
  createdAt: string;
}
export interface TicketList { data: SupportTicket[]; total: number }
