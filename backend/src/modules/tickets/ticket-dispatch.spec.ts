import { UnauthorizedException, ServiceUnavailableException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { TicketDispatch } from './ticket-dispatch.js';

const id = 'd42c33ca-3444-44d2-904b-67438868a425';
const config = { AI_SERVICE_URL: 'http://ai:8000/', TICKET_DISPATCH_SECRET: 'test-dispatch', TICKET_CALLBACK_SECRET: 'test-callback' };
const service = (overrides: Record<string, string> = {}) => new TicketDispatch(new ConfigService({ ...config, ...overrides }));

afterEach(() => vi.unstubAllGlobals());

describe('confirmed ticket transport', () => {
  it('sends only the persisted confirmation reference and does not forward its credential on redirects', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: 'ticket-1' }), { status: 200 }));
    vi.stubGlobal('fetch', fetch);
    await service().dispatch(id);
    expect(fetch).toHaveBeenCalledWith('http://ai:8000/api/v1/internal/tickets/execute', {
      method: 'POST', redirect: 'error', signal: expect.any(AbortSignal),
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer test-dispatch' },
      body: JSON.stringify({ confirmation_id: id }),
    });
  });

  it('cannot dispatch with missing or reused credentials', async () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    for (const secret of ['', 'test-callback']) {
      await expect(service({ TICKET_DISPATCH_SECRET: secret }).dispatch(id)).rejects.toBeInstanceOf(ServiceUnavailableException);
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it('requires the callback credential, not the outbound credential', () => {
    expect(() => service().authorizeCallback('Bearer test-callback')).not.toThrow();
    expect(() => service().authorizeCallback('Bearer test-dispatch')).toThrow(UnauthorizedException);
    expect(() => service().authorizeCallback(undefined)).toThrow(UnauthorizedException);
    expect(() => service({ TICKET_CALLBACK_SECRET: '' }).authorizeCallback('Bearer test-callback')).toThrow(ServiceUnavailableException);
  });

  it('returns a retryable error without surfacing upstream response content', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('private upstream diagnostics', { status: 502 })));
    await expect(service().dispatch(id)).rejects.toThrow('Ticket execution is unavailable');
  });
});
