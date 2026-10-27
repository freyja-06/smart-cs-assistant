import { describe, it, expect } from 'vitest';
import { getMetadataArgsStorage } from 'typeorm';
import {
  ChatConversation,
  ChatMessage,
  SupportTicket,
  TicketMessage,
  ConversationStatus,
  ChatSender,
  TicketStatus,
  TicketSender,
} from './index.js';

describe('Chat and Ticket entities metadata', () => {
  const storage = getMetadataArgsStorage();

  describe('ChatConversation entity metadata', () => {
    it('should map to "chat_conversations" table', () => {
      const table = storage.tables.find((t) => t.target === ChatConversation);
      expect(table).toBeDefined();
      expect(table?.name).toBe('chat_conversations');
    });

    it('should have uuid primary key on id', () => {
      const idGen = storage.generations.find(
        (g) => g.target === ChatConversation && g.propertyName === 'id',
      );
      expect(idGen).toBeDefined();
      expect(idGen?.strategy).toBe('uuid');

      const idCol = storage.columns.find(
        (c) => c.target === ChatConversation && c.propertyName === 'id',
      );
      expect(idCol).toBeDefined();
      expect(idCol?.options.primary).toBe(true);
    });

    it('should have snake_case DB column names for all columns', () => {
      const convColumns = storage.columns.filter((c) => c.target === ChatConversation);
      const dbColumnNames = convColumns.map(
        (c) => c.options.name || c.propertyName,
      );

      for (const colName of dbColumnNames) {
        expect(colName).toMatch(/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/);
      }

      expect(dbColumnNames).toContain('id');
      expect(dbColumnNames).toContain('user_id');
      expect(dbColumnNames).toContain('product_id');
      expect(dbColumnNames).toContain('status');
      expect(dbColumnNames).toContain('created_at');
      expect(dbColumnNames).toContain('updated_at');
    });

    it('should have user_id column as NOT NULL uuid with index', () => {
      const userIdCol = storage.columns.find(
        (c) => c.target === ChatConversation && c.propertyName === 'userId',
      );
      expect(userIdCol).toBeDefined();
      expect(userIdCol?.options.name).toBe('user_id');
      expect(userIdCol?.options.type).toBe('uuid');
      expect(userIdCol?.options.nullable).toBeFalsy();

      const index = storage.indices.find(
        (i) => i.target === ChatConversation && (i.columns as string[])?.includes('userId'),
      );
      expect(index).toBeDefined();
    });

    it('should have user relation with CASCADE onDelete and join column user_id', () => {
      const userRel = storage.relations.find(
        (r) => r.target === ChatConversation && r.propertyName === 'user',
      );
      expect(userRel).toBeDefined();
      expect(userRel?.relationType).toBe('many-to-one');
      expect(userRel?.options.nullable).toBe(false);
      expect(userRel?.options.onDelete).toBe('CASCADE');

      const joinCol = storage.joinColumns.find(
        (j) => j.target === ChatConversation && j.propertyName === 'user',
      );
      expect(joinCol).toBeDefined();
      expect(joinCol?.name).toBe('user_id');
    });

    it('should have product_id column as nullable uuid', () => {
      const prodIdCol = storage.columns.find(
        (c) => c.target === ChatConversation && c.propertyName === 'productId',
      );
      expect(prodIdCol).toBeDefined();
      expect(prodIdCol?.options.name).toBe('product_id');
      expect(prodIdCol?.options.type).toBe('uuid');
      expect(prodIdCol?.options.nullable).toBe(true);
    });

    it('should have product relation with SET NULL onDelete and join column product_id', () => {
      const prodRel = storage.relations.find(
        (r) => r.target === ChatConversation && r.propertyName === 'product',
      );
      expect(prodRel).toBeDefined();
      expect(prodRel?.relationType).toBe('many-to-one');
      expect(prodRel?.options.nullable).toBe(true);
      expect(prodRel?.options.onDelete).toBe('SET NULL');

      const joinCol = storage.joinColumns.find(
        (j) => j.target === ChatConversation && j.propertyName === 'product',
      );
      expect(joinCol).toBeDefined();
      expect(joinCol?.name).toBe('product_id');
    });

    it('should have status as enum with default ACTIVE', () => {
      const statusCol = storage.columns.find(
        (c) => c.target === ChatConversation && c.propertyName === 'status',
      );
      expect(statusCol).toBeDefined();
      expect(statusCol?.options.type).toBe('enum');
      expect(statusCol?.options.enum).toEqual(ConversationStatus);
      expect(statusCol?.options.default).toBe(ConversationStatus.ACTIVE);
    });

    it('should have created_at and updated_at timestamps', () => {
      const createdAtCol = storage.columns.find(
        (c) => c.target === ChatConversation && (c.options.name === 'created_at' || c.propertyName === 'createdAt'),
      );
      expect(createdAtCol).toBeDefined();

      const updatedAtCol = storage.columns.find(
        (c) => c.target === ChatConversation && (c.options.name === 'updated_at' || c.propertyName === 'updatedAt'),
      );
      expect(updatedAtCol).toBeDefined();
    });

    it('should have one-to-many messages relation to ChatMessage', () => {
      const messagesRel = storage.relations.find(
        (r) => r.target === ChatConversation && r.propertyName === 'messages',
      );
      expect(messagesRel).toBeDefined();
      expect(messagesRel?.relationType).toBe('one-to-many');
    });
  });

  describe('ChatMessage entity metadata', () => {
    it('should map to "chat_messages" table', () => {
      const table = storage.tables.find((t) => t.target === ChatMessage);
      expect(table).toBeDefined();
      expect(table?.name).toBe('chat_messages');
    });

    it('should have uuid primary key on id', () => {
      const idGen = storage.generations.find(
        (g) => g.target === ChatMessage && g.propertyName === 'id',
      );
      expect(idGen).toBeDefined();
      expect(idGen?.strategy).toBe('uuid');

      const idCol = storage.columns.find(
        (c) => c.target === ChatMessage && c.propertyName === 'id',
      );
      expect(idCol).toBeDefined();
      expect(idCol?.options.primary).toBe(true);
    });

    it('should have snake_case DB column names for all columns', () => {
      const msgColumns = storage.columns.filter((c) => c.target === ChatMessage);
      const dbColumnNames = msgColumns.map(
        (c) => c.options.name || c.propertyName,
      );

      for (const colName of dbColumnNames) {
        expect(colName).toMatch(/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/);
      }

      expect(dbColumnNames).toContain('id');
      expect(dbColumnNames).toContain('conversation_id');
      expect(dbColumnNames).toContain('sender');
      expect(dbColumnNames).toContain('content');
      expect(dbColumnNames).toContain('citations');
      expect(dbColumnNames).toContain('safety_warning');
      expect(dbColumnNames).toContain('created_at');
    });

    it('should have created_at and NO updated_at', () => {
      const createdAtCol = storage.columns.find(
        (c) => c.target === ChatMessage && (c.options.name === 'created_at' || c.propertyName === 'createdAt'),
      );
      expect(createdAtCol).toBeDefined();

      const updatedAtCol = storage.columns.find(
        (c) => c.target === ChatMessage && (c.options.name === 'updated_at' || c.propertyName === 'updatedAt'),
      );
      expect(updatedAtCol).toBeUndefined();
    });

    it('should have conversation_id column as NOT NULL uuid with index', () => {
      const convIdCol = storage.columns.find(
        (c) => c.target === ChatMessage && c.propertyName === 'conversationId',
      );
      expect(convIdCol).toBeDefined();
      expect(convIdCol?.options.name).toBe('conversation_id');
      expect(convIdCol?.options.type).toBe('uuid');
      expect(convIdCol?.options.nullable).toBeFalsy();

      const index = storage.indices.find(
        (i) => i.target === ChatMessage && (i.columns as string[])?.includes('conversationId'),
      );
      expect(index).toBeDefined();
    });

    it('should have conversation relation with CASCADE onDelete and join column conversation_id', () => {
      const convRel = storage.relations.find(
        (r) => r.target === ChatMessage && r.propertyName === 'conversation',
      );
      expect(convRel).toBeDefined();
      expect(convRel?.relationType).toBe('many-to-one');
      expect(convRel?.options.nullable).toBe(false);
      expect(convRel?.options.onDelete).toBe('CASCADE');

      const joinCol = storage.joinColumns.find(
        (j) => j.target === ChatMessage && j.propertyName === 'conversation',
      );
      expect(joinCol).toBeDefined();
      expect(joinCol?.name).toBe('conversation_id');
    });

    it('should have sender as enum ChatSender with NOT NULL and no default', () => {
      const senderCol = storage.columns.find(
        (c) => c.target === ChatMessage && c.propertyName === 'sender',
      );
      expect(senderCol).toBeDefined();
      expect(senderCol?.options.type).toBe('enum');
      expect(senderCol?.options.enum).toEqual(ChatSender);
      expect(senderCol?.options.nullable).toBeFalsy();
      expect(senderCol?.options.default).toBeUndefined();
    });

    it('should have content as text NOT NULL', () => {
      const contentCol = storage.columns.find(
        (c) => c.target === ChatMessage && c.propertyName === 'content',
      );
      expect(contentCol).toBeDefined();
      expect(contentCol?.options.type).toBe('text');
      expect(contentCol?.options.nullable).toBeFalsy();
    });

    it('should have citations as jsonb NOT NULL with default "[]"', () => {
      const citationsCol = storage.columns.find(
        (c) => c.target === ChatMessage && c.propertyName === 'citations',
      );
      expect(citationsCol).toBeDefined();
      expect(citationsCol?.options.type).toBe('jsonb');
      expect(citationsCol?.options.nullable).toBeFalsy();
      expect(typeof citationsCol?.options.default).toBe('function');
      const defaultFn = citationsCol?.options.default as (() => string) | undefined;
      const defaultVal = defaultFn ? defaultFn() : undefined;
      expect(defaultVal).toBe("'[]'");
    });

    it('should have safety_warning as text nullable', () => {
      const safetyCol = storage.columns.find(
        (c) => c.target === ChatMessage && c.propertyName === 'safetyWarning',
      );
      expect(safetyCol).toBeDefined();
      expect(safetyCol?.options.name).toBe('safety_warning');
      expect(safetyCol?.options.type).toBe('text');
      expect(safetyCol?.options.nullable).toBe(true);
    });
  });

  describe('SupportTicket entity metadata', () => {
    it('should map to "support_tickets" table', () => {
      const table = storage.tables.find((t) => t.target === SupportTicket);
      expect(table).toBeDefined();
      expect(table?.name).toBe('support_tickets');
    });

    it('should have uuid primary key on id', () => {
      const idGen = storage.generations.find(
        (g) => g.target === SupportTicket && g.propertyName === 'id',
      );
      expect(idGen).toBeDefined();
      expect(idGen?.strategy).toBe('uuid');

      const idCol = storage.columns.find(
        (c) => c.target === SupportTicket && c.propertyName === 'id',
      );
      expect(idCol).toBeDefined();
      expect(idCol?.options.primary).toBe(true);
    });

    it('should have snake_case DB column names for all columns', () => {
      const ticketColumns = storage.columns.filter((c) => c.target === SupportTicket);
      const dbColumnNames = ticketColumns.map(
        (c) => c.options.name || c.propertyName,
      );

      for (const colName of dbColumnNames) {
        expect(colName).toMatch(/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/);
      }

      expect(dbColumnNames).toContain('id');
      expect(dbColumnNames).toContain('conversation_id');
      expect(dbColumnNames).toContain('user_id');
      expect(dbColumnNames).toContain('product_id');
      expect(dbColumnNames).toContain('error_code');
      expect(dbColumnNames).toContain('issue_description');
      expect(dbColumnNames).toContain('steps_already_tried');
      expect(dbColumnNames).toContain('status');
      expect(dbColumnNames).toContain('created_by_ai');
      expect(dbColumnNames).toContain('created_at');
      expect(dbColumnNames).toContain('updated_at');
    });

    it('should have conversation_id column as nullable uuid', () => {
      const convIdCol = storage.columns.find(
        (c) => c.target === SupportTicket && c.propertyName === 'conversationId',
      );
      expect(convIdCol).toBeDefined();
      expect(convIdCol?.options.name).toBe('conversation_id');
      expect(convIdCol?.options.type).toBe('uuid');
      expect(convIdCol?.options.nullable).toBe(true);
    });

    it('should have conversation relation with SET NULL onDelete and join column conversation_id', () => {
      const convRel = storage.relations.find(
        (r) => r.target === SupportTicket && r.propertyName === 'conversation',
      );
      expect(convRel).toBeDefined();
      expect(convRel?.relationType).toBe('many-to-one');
      expect(convRel?.options.nullable).toBe(true);
      expect(convRel?.options.onDelete).toBe('SET NULL');

      const joinCol = storage.joinColumns.find(
        (j) => j.target === SupportTicket && j.propertyName === 'conversation',
      );
      expect(joinCol).toBeDefined();
      expect(joinCol?.name).toBe('conversation_id');
    });

    it('should have user_id column as NOT NULL uuid with index', () => {
      const userIdCol = storage.columns.find(
        (c) => c.target === SupportTicket && c.propertyName === 'userId',
      );
      expect(userIdCol).toBeDefined();
      expect(userIdCol?.options.name).toBe('user_id');
      expect(userIdCol?.options.type).toBe('uuid');
      expect(userIdCol?.options.nullable).toBeFalsy();

      const index = storage.indices.find(
        (i) => i.target === SupportTicket && (i.columns as string[])?.includes('userId'),
      );
      expect(index).toBeDefined();
    });

    it('should have user relation with CASCADE onDelete and join column user_id', () => {
      const userRel = storage.relations.find(
        (r) => r.target === SupportTicket && r.propertyName === 'user',
      );
      expect(userRel).toBeDefined();
      expect(userRel?.relationType).toBe('many-to-one');
      expect(userRel?.options.nullable).toBe(false);
      expect(userRel?.options.onDelete).toBe('CASCADE');

      const joinCol = storage.joinColumns.find(
        (j) => j.target === SupportTicket && j.propertyName === 'user',
      );
      expect(joinCol).toBeDefined();
      expect(joinCol?.name).toBe('user_id');
    });

    it('should have product_id column as NOT NULL uuid', () => {
      const prodIdCol = storage.columns.find(
        (c) => c.target === SupportTicket && c.propertyName === 'productId',
      );
      expect(prodIdCol).toBeDefined();
      expect(prodIdCol?.options.name).toBe('product_id');
      expect(prodIdCol?.options.type).toBe('uuid');
      expect(prodIdCol?.options.nullable).toBeFalsy();
    });

    it('should have product relation with RESTRICT onDelete and join column product_id', () => {
      const prodRel = storage.relations.find(
        (r) => r.target === SupportTicket && r.propertyName === 'product',
      );
      expect(prodRel).toBeDefined();
      expect(prodRel?.relationType).toBe('many-to-one');
      expect(prodRel?.options.nullable).toBe(false);
      expect(prodRel?.options.onDelete).toBe('RESTRICT');

      const joinCol = storage.joinColumns.find(
        (j) => j.target === SupportTicket && j.propertyName === 'product',
      );
      expect(joinCol).toBeDefined();
      expect(joinCol?.name).toBe('product_id');
    });

    it('should have error_code column as nullable varchar', () => {
      const errCodeCol = storage.columns.find(
        (c) => c.target === SupportTicket && c.propertyName === 'errorCode',
      );
      expect(errCodeCol).toBeDefined();
      expect(errCodeCol?.options.name).toBe('error_code');
      expect(errCodeCol?.options.type).toBe('varchar');
      expect(errCodeCol?.options.nullable).toBe(true);
    });

    it('should have issue_description as text NOT NULL', () => {
      const issueCol = storage.columns.find(
        (c) => c.target === SupportTicket && c.propertyName === 'issueDescription',
      );
      expect(issueCol).toBeDefined();
      expect(issueCol?.options.name).toBe('issue_description');
      expect(issueCol?.options.type).toBe('text');
      expect(issueCol?.options.nullable).toBeFalsy();
    });

    it('should have steps_already_tried as text NOT NULL', () => {
      const stepsCol = storage.columns.find(
        (c) => c.target === SupportTicket && c.propertyName === 'stepsAlreadyTried',
      );
      expect(stepsCol).toBeDefined();
      expect(stepsCol?.options.name).toBe('steps_already_tried');
      expect(stepsCol?.options.type).toBe('text');
      expect(stepsCol?.options.nullable).toBeFalsy();
    });

    it('should have status as enum with default OPEN', () => {
      const statusCol = storage.columns.find(
        (c) => c.target === SupportTicket && c.propertyName === 'status',
      );
      expect(statusCol).toBeDefined();
      expect(statusCol?.options.type).toBe('enum');
      expect(statusCol?.options.enum).toEqual(TicketStatus);
      expect(statusCol?.options.default).toBe(TicketStatus.OPEN);
    });

    it('should have created_by_ai as boolean NOT NULL with default false', () => {
      const aiCol = storage.columns.find(
        (c) => c.target === SupportTicket && c.propertyName === 'createdByAi',
      );
      expect(aiCol).toBeDefined();
      expect(aiCol?.options.name).toBe('created_by_ai');
      expect(aiCol?.options.type).toBe('boolean');
      expect(aiCol?.options.nullable).toBeFalsy();
      expect(aiCol?.options.default).toBe(false);
    });

    it('should have created_at and updated_at timestamps', () => {
      const createdAtCol = storage.columns.find(
        (c) => c.target === SupportTicket && (c.options.name === 'created_at' || c.propertyName === 'createdAt'),
      );
      expect(createdAtCol).toBeDefined();

      const updatedAtCol = storage.columns.find(
        (c) => c.target === SupportTicket && (c.options.name === 'updated_at' || c.propertyName === 'updatedAt'),
      );
      expect(updatedAtCol).toBeDefined();
    });

    it('should have one-to-many messages relation to TicketMessage', () => {
      const messagesRel = storage.relations.find(
        (r) => r.target === SupportTicket && r.propertyName === 'messages',
      );
      expect(messagesRel).toBeDefined();
      expect(messagesRel?.relationType).toBe('one-to-many');
    });
  });

  describe('TicketMessage entity metadata', () => {
    it('should map to "ticket_messages" table', () => {
      const table = storage.tables.find((t) => t.target === TicketMessage);
      expect(table).toBeDefined();
      expect(table?.name).toBe('ticket_messages');
    });

    it('should have uuid primary key on id', () => {
      const idGen = storage.generations.find(
        (g) => g.target === TicketMessage && g.propertyName === 'id',
      );
      expect(idGen).toBeDefined();
      expect(idGen?.strategy).toBe('uuid');

      const idCol = storage.columns.find(
        (c) => c.target === TicketMessage && c.propertyName === 'id',
      );
      expect(idCol).toBeDefined();
      expect(idCol?.options.primary).toBe(true);
    });

    it('should have snake_case DB column names for all columns', () => {
      const msgColumns = storage.columns.filter((c) => c.target === TicketMessage);
      const dbColumnNames = msgColumns.map(
        (c) => c.options.name || c.propertyName,
      );

      for (const colName of dbColumnNames) {
        expect(colName).toMatch(/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/);
      }

      expect(dbColumnNames).toContain('id');
      expect(dbColumnNames).toContain('ticket_id');
      expect(dbColumnNames).toContain('sender');
      expect(dbColumnNames).toContain('content');
      expect(dbColumnNames).toContain('created_at');
    });

    it('should have created_at and NO updated_at', () => {
      const createdAtCol = storage.columns.find(
        (c) => c.target === TicketMessage && (c.options.name === 'created_at' || c.propertyName === 'createdAt'),
      );
      expect(createdAtCol).toBeDefined();

      const updatedAtCol = storage.columns.find(
        (c) => c.target === TicketMessage && (c.options.name === 'updated_at' || c.propertyName === 'updatedAt'),
      );
      expect(updatedAtCol).toBeUndefined();
    });

    it('should have ticket_id column as NOT NULL uuid with index', () => {
      const ticketIdCol = storage.columns.find(
        (c) => c.target === TicketMessage && c.propertyName === 'ticketId',
      );
      expect(ticketIdCol).toBeDefined();
      expect(ticketIdCol?.options.name).toBe('ticket_id');
      expect(ticketIdCol?.options.type).toBe('uuid');
      expect(ticketIdCol?.options.nullable).toBeFalsy();

      const index = storage.indices.find(
        (i) => i.target === TicketMessage && (i.columns as string[])?.includes('ticketId'),
      );
      expect(index).toBeDefined();
    });

    it('should have ticket relation with CASCADE onDelete and join column ticket_id', () => {
      const ticketRel = storage.relations.find(
        (r) => r.target === TicketMessage && r.propertyName === 'ticket',
      );
      expect(ticketRel).toBeDefined();
      expect(ticketRel?.relationType).toBe('many-to-one');
      expect(ticketRel?.options.nullable).toBe(false);
      expect(ticketRel?.options.onDelete).toBe('CASCADE');

      const joinCol = storage.joinColumns.find(
        (j) => j.target === TicketMessage && j.propertyName === 'ticket',
      );
      expect(joinCol).toBeDefined();
      expect(joinCol?.name).toBe('ticket_id');
    });

    it('should have sender as enum TicketSender with NOT NULL', () => {
      const senderCol = storage.columns.find(
        (c) => c.target === TicketMessage && c.propertyName === 'sender',
      );
      expect(senderCol).toBeDefined();
      expect(senderCol?.options.type).toBe('enum');
      expect(senderCol?.options.enum).toEqual(TicketSender);
      expect(senderCol?.options.nullable).toBeFalsy();
    });

    it('should have content as text NOT NULL', () => {
      const contentCol = storage.columns.find(
        (c) => c.target === TicketMessage && c.propertyName === 'content',
      );
      expect(contentCol).toBeDefined();
      expect(contentCol?.options.type).toBe('text');
      expect(contentCol?.options.nullable).toBeFalsy();
    });
  });
});
