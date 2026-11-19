import type { SupportTicket } from '../../entities/index.js';

export interface PublicTicket {
  id: string;
  ticketCode: string;
  conversationId: string | null;
  userId: string;
  productModel: string | null;
  errorCode: string | null;
  subject: string;
  description: string;
  status: SupportTicket['status'];
  createdAt: Date;
  updatedAt: Date;
  createdByAi: boolean;
}

export function toPublicTicket(ticket: SupportTicket): PublicTicket {
  return {
    id: ticket.id,
    ticketCode: ticket.ticketCode,
    conversationId: ticket.conversationId,
    userId: ticket.userId,
    productModel: ticket.productModel,
    errorCode: ticket.errorCode,
    subject: ticket.subject,
    description: ticket.issueDescription,
    status: ticket.status,
    createdAt: ticket.createdAt,
    updatedAt: ticket.updatedAt,
    createdByAi: ticket.createdByAi,
  };
}
