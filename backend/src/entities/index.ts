export * from './enums.js';
export * from './user.entity.js';
export * from './product.entity.js';
export * from './knowledge-document.entity.js';
export * from './document-chunk.entity.js';
export * from './chat-conversation.entity.js';
export * from './chat-message.entity.js';
export * from './support-ticket.entity.js';
export * from './ticket-message.entity.js';
export * from './ticket-confirmation.entity.js';

import { User } from './user.entity.js';
import { Product } from './product.entity.js';
import { KnowledgeDocument } from './knowledge-document.entity.js';
import { DocumentChunk } from './document-chunk.entity.js';
import { ChatConversation } from './chat-conversation.entity.js';
import { ChatMessage } from './chat-message.entity.js';
import { SupportTicket } from './support-ticket.entity.js';
import { TicketMessage } from './ticket-message.entity.js';
import { TicketConfirmation } from './ticket-confirmation.entity.js';

export const ENTITIES = [
  User,
  Product,
  KnowledgeDocument,
  DocumentChunk,
  ChatConversation,
  ChatMessage,
  SupportTicket,
  TicketMessage,
  TicketConfirmation,
];
