import { describe, expect, it } from 'vitest';
import { toPublicTicket } from './ticket-response.js';

describe('ticket response boundary', () => {
  it('maps entity fields without exposing internal evidence or idempotency data', () => {
    expect(toPublicTicket({
      id: 'ticket-1', ticketCode: 'TK-1', conversationId: null, userId: 'user-1',
      productModel: 'WM', errorCode: 'OE', subject: 'Help', issueDescription: 'Broken',
      status: 'open', createdAt: new Date('2026-01-01T00:00:00Z'), updatedAt: new Date('2026-01-01T01:00:00Z'),
      createdByAi: true, mcpToolLogs: [{ tool: 'lookup_error_code', status: 'ok' }],
      manualIdempotencyKey: 'secret', manualPayloadHash: 'secret-hash',
    } as any)).toEqual({
      id: 'ticket-1', ticketCode: 'TK-1', conversationId: null, userId: 'user-1',
      productModel: 'WM', errorCode: 'OE', subject: 'Help', description: 'Broken', status: 'open',
      createdAt: new Date('2026-01-01T00:00:00Z'), updatedAt: new Date('2026-01-01T01:00:00Z'), createdByAi: true,
    });
  });
});
