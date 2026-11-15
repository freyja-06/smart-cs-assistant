/** Ticket API types. */
export interface ConfirmTicketInput {
  conversationId: string;
  productModel: string;
  errorCode?: string;
  issueDescription: string;
  stepsAlreadyTried?: string;
}
export interface SupportTicket {
  id: string;
  conversationId?: string | null;
  issueDescription: string;
  status: string;
  createdAt: string;
}
export interface TicketList { data: SupportTicket[]; total: number }
