// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from './lib/api';
import { ticketsApi } from './services/tickets';

const summary = { id: 't-1', ticketCode: 'TK-1', subject: 'Lỗi', status: 'open', createdAt: '2026-01-01T00:00:00Z' };

afterEach(() => vi.restoreAllMocks());

describe('tickets API adapter', () => {
  it('confirms a proposal without forwarding conversation or MCP log fields', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: summary });
    const input = { proposal_id: '11111111-1111-4111-8111-111111111111', subject: 'Lỗi', description: 'Mô tả', product_model: 'LG', conversation_id: 'ignored', mcp_tool_logs: ['ignored'] };
    await ticketsApi.confirm(input);
    expect(post).toHaveBeenCalledWith('/tickets/confirm', {
      proposal_id: input.proposal_id, subject: 'Lỗi', description: 'Mô tả', product_model: 'LG',
    });
  });

  it('creates a manual ticket using separate description and steps plus the caller’s idempotency key', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: summary });
    const input = { subject: 'Lỗi', description: 'Mô tả', steps_already_tried: 'Đã thử', conversation_id: 'c' };
    await expect(ticketsApi.create(input, 'stable-key')).resolves.toEqual(summary);
    expect(post).toHaveBeenCalledWith('/tickets', input, { headers: { 'Idempotency-Key': 'stable-key' } });
  });

  it('lists with status and pagination and keeps identity-safe callers in control of the query key', async () => {
    const get = vi.spyOn(api, 'get').mockResolvedValue({ data: { data: [summary], total: 1 } });
    await ticketsApi.getAll({ status: 'in_progress', page: 2, limit: 10 });
    expect(get).toHaveBeenCalledWith('/tickets', { params: { status: 'in_progress', page: 2, limit: 10 }, signal: undefined });
  });

  it('returns detail and reverses newest-first message pages for chronological rendering', async () => {
    const get = vi.spyOn(api, 'get')
      .mockResolvedValueOnce({ data: { ...summary, description: 'Mô tả', userId: 'u', productModel: null, errorCode: null, createdByAi: true, updatedAt: summary.createdAt } })
      .mockResolvedValueOnce({ data: { data: [
        { id: 'm2', sender: 'admin', senderUserId: 'a', content: 'Sau', createdAt: '2026-01-02T00:00:00Z' },
        { id: 'm1', sender: 'user', senderUserId: 'u', content: 'Trước', createdAt: '2026-01-01T00:00:00Z' },
      ], total: 2 } });
    await expect(ticketsApi.getById('t-1')).resolves.toMatchObject({ id: 't-1', description: 'Mô tả' });
    await expect(ticketsApi.getMessages('t-1', { page: 1, limit: 20 })).resolves.toEqual({ data: [
      { id: 'm1', sender: 'user', senderUserId: 'u', content: 'Trước', createdAt: '2026-01-01T00:00:00Z' },
      { id: 'm2', sender: 'admin', senderUserId: 'a', content: 'Sau', createdAt: '2026-01-02T00:00:00Z' },
    ], total: 2 });
    expect(get).toHaveBeenLastCalledWith('/tickets/t-1/messages', { params: { page: 1, limit: 20 }, signal: undefined });
  });

  it('creates replies and restricts status payload to the backend status transition shape', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { id: 'm', sender: 'user', senderUserId: 'u', content: 'Xin chào', createdAt: 'now' } });
    const patch = vi.spyOn(api, 'patch').mockResolvedValue({ data: summary });
    await ticketsApi.addMessage('t-1', 'Xin chào');
    await ticketsApi.updateStatus('t-1', 'in_progress');
    expect(post).toHaveBeenCalledWith('/tickets/t-1/messages', { content: 'Xin chào' });
    expect(patch).toHaveBeenCalledWith('/tickets/t-1/status', { status: 'in_progress' });
  });
});
