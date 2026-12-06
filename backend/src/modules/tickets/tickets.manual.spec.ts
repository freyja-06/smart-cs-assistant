import { describe, it, expect, vi } from 'vitest';
import { ConflictException, NotFoundException } from '@nestjs/common';
import { TicketsService } from './tickets.service.js';
import { TicketStatus, UserRole } from '../../entities/index.js';

describe('manual ticket lifecycle', () => {
 const owner = { id: 'owner', email: 'x', role: UserRole.USER };
 const admin = { id: 'admin', email: 'x', role: UserRole.ADMIN };
 it('hides other owners tickets', async () => {
   const repo = {findOne: vi.fn().mockResolvedValue(null)};
   const service = new TicketsService(repo as any, {} as any, {} as any, {} as any, {} as any, {} as any);
   await expect(service.detail(owner, 'id')).rejects.toBeInstanceOf(NotFoundException);
 });
 it('rejects invalid status transitions under a database row lock', async () => {
   const manager = { findOne: vi.fn().mockResolvedValue({ status: TicketStatus.OPEN }), save: vi.fn() };
   const repo = {manager: {transaction: (fn: any) => fn(manager)}};
   const service = new TicketsService(repo as any, {} as any, {} as any, {} as any, {} as any, {} as any);
   await expect(service.updateStatus(admin, 'id', { status: TicketStatus.CLOSED })).rejects.toBeInstanceOf(ConflictException);
   expect(manager.findOne.mock.calls[0][1].lock).toEqual({mode:'pessimistic_write'});
 });
 it('rejects sending to a closed ticket inside a locked transaction', async () => {
   const manager = { findOne: vi.fn().mockResolvedValue({ userId:'owner', status: TicketStatus.CLOSED }), save: vi.fn() };
   const repo = {manager: {transaction: (fn: any) => fn(manager)}};
   const service = new TicketsService(repo as any, {} as any, {} as any, {} as any, {} as any, {} as any);
   await expect(service.sendMessage(owner, 'id', {content:'hello'})).rejects.toBeInstanceOf(ConflictException);
   expect(manager.findOne.mock.calls[0][1].lock).toEqual({mode:'pessimistic_write'});
 });
});
