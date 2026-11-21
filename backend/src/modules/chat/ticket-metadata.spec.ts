import { describe, expect, it } from 'vitest';
import { normalizeTicketAction, normalizeToolLogs } from './ticket-metadata.js';

describe('ticket metadata boundary', () => {
  it('accepts a valid draft and adds the server proposal ID', () => {
    expect(normalizeTicketAction({ action: 'create_ticket', payload: { subject: 'Help', description: 'Broken' } }, 'proposal-id')).toEqual({
      action: 'create_ticket', proposal_id: 'proposal-id', payload: { subject: 'Help', description: 'Broken' },
    });
  });

  it('drops malformed action and untrusted logs', () => {
    expect(normalizeTicketAction({ action: 'create_ticket', payload: { subject: 3 } }, 'id')).toBeNull();
    expect(normalizeToolLogs({ logs: [{ tool: 'lookup_error_code', status: 'ok', arguments: { secret: 'private' } }, { tool: 'arbitrary', status: 'ok' }, { tool: 'search_user_manuals', status: 'bad' }] })).toEqual([{ tool: 'lookup_error_code', status: 'ok' }]);
  });
});
