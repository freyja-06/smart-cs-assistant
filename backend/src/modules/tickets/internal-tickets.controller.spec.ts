import { UnauthorizedException } from '@nestjs/common';
import { describe, expect, it, vi } from 'vitest';
import { InternalTicketsController } from './internal-tickets.controller.js';

const ticket = { id: 'ticket-1', ticketCode: 'TK-1', status: 'open', subject: 'Help' };

describe('internal ticket callback', () => {
  it('requires callback authentication and executes only by confirmation reference', async () => {
    const dispatch = { authorizeCallback: vi.fn(), executeConfirmation: vi.fn().mockResolvedValue(ticket) };
    const controller = new InternalTicketsController(dispatch as any, dispatch as any);
    await expect(controller.execute('Bearer callback', { confirmation_id: 'confirmation-1' })).resolves.toEqual(ticket);
    expect(dispatch.authorizeCallback).toHaveBeenCalledWith('Bearer callback');
    expect(dispatch.executeConfirmation).toHaveBeenCalledWith('confirmation-1');
  });

  it('does not execute when callback authentication fails', async () => {
    const dispatch = { authorizeCallback: vi.fn(() => { throw new UnauthorizedException(); }), executeConfirmation: vi.fn() };
    const controller = new InternalTicketsController(dispatch as any, dispatch as any);
    await expect(controller.execute('Bearer bad', { confirmation_id: 'confirmation-1' })).rejects.toBeInstanceOf(UnauthorizedException);
    expect(dispatch.executeConfirmation).not.toHaveBeenCalled();
  });
});
