import { describe, it, expect, beforeEach, vi } from 'vitest';
import { plainToInstance } from 'class-transformer';
import { validate } from 'class-validator';
import { TicketsController } from './tickets.controller.js';
import { TicketsService } from './tickets.service.js';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { RolesGuard } from '../auth/roles.guard.js';
import { ROLES_KEY } from '../auth/roles.decorator.js';
import { ConfirmTicketDto, ListTicketsDto } from './dto/index.js';
import { TicketStatus, UserRole } from '../../entities/enums.js';
import type { JwtUser } from '../auth/auth.types.js';

describe('TicketsController', () => {
  let controller: TicketsController;
  let service: TicketsService;

  const mockUser: JwtUser = {
    id: 'user-uuid-1111',
    email: 'user@example.com',
    role: UserRole.USER,
  };

  const mockService = {
    confirm: vi.fn(),
    list: vi.fn(),
  };

  beforeEach(() => {
    vi.clearAllMocks();
    service = mockService as unknown as TicketsService;
    controller = new TicketsController(service);
  });

  describe('metadata & guards', () => {
    it('has JwtAuthGuard and RolesGuard at class level', () => {
      const guards = Reflect.getMetadata('__guards__', TicketsController);
      expect(guards).toBeDefined();
      expect(guards).toContain(JwtAuthGuard);
      expect(guards).toContain(RolesGuard);
    });

    it('confirm route has @Roles(user) only (admin cannot confirm -> 403 by RolesGuard)', () => {
      const roles = Reflect.getMetadata(
        ROLES_KEY,
        TicketsController.prototype.confirm,
      );
      expect(roles).toBeDefined();
      expect(roles).toEqual([UserRole.USER]);
      expect(roles).not.toContain(UserRole.ADMIN);
    });

    it('list route allows both user and admin roles', () => {
      const roles = Reflect.getMetadata(
        ROLES_KEY,
        TicketsController.prototype.list,
      );
      expect(roles).toBeDefined();
      expect(roles).toContain(UserRole.USER);
      expect(roles).toContain(UserRole.ADMIN);
    });
  });

  describe('handlers', () => {
    it('confirm delegates to ticketsService.confirm', async () => {
      const dto: ConfirmTicketDto = {
        conversation_id: 'a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11',
        subject: 'Lỗi động cơ',
        description: 'Chi tiết lỗi',
      };
      const expectedRes = {
        id: 'ticket-1',
        ticketCode: 'TK-20261112-001',
        status: TicketStatus.OPEN,
        subject: 'Lỗi động cơ',
        createdAt: new Date(),
      };
      mockService.confirm.mockResolvedValue(expectedRes);

      const res = await controller.confirm(mockUser, dto);

      expect(mockService.confirm).toHaveBeenCalledWith(mockUser, dto);
      expect(res).toBe(expectedRes);
    });

    it('list delegates to ticketsService.list', async () => {
      const query: ListTicketsDto = { page: 1, limit: 10 };
      const expectedRes = { data: [], total: 0 };
      mockService.list.mockResolvedValue(expectedRes);

      const res = await controller.list(mockUser, query);

      expect(mockService.list).toHaveBeenCalledWith(mockUser, query);
      expect(res).toBe(expectedRes);
    });
  });

  describe('ConfirmTicketDto validation', () => {
    const validPayload = {
      conversation_id: 'a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11',
      product_model: 'T2310VBTN',
      error_code: 'OE',
      subject: 'Lỗi xả nước',
      description: 'Máy giặt không thể thoát nước',
      mcp_tool_logs: ['log1'],
    };

    it('valid DTO passes validation', async () => {
      const dto = plainToInstance(ConfirmTicketDto, validPayload);
      const errors = await validate(dto);
      expect(errors).toHaveLength(0);
    });

    it('missing subject -> 400', async () => {
      const dto = plainToInstance(ConfirmTicketDto, {
        ...validPayload,
        subject: undefined,
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors.some((e) => e.property === 'subject')).toBe(true);
    });

    it('whitespace-only subject -> 400', async () => {
      const dto = plainToInstance(ConfirmTicketDto, {
        ...validPayload,
        subject: '   ',
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors.some((e) => e.property === 'subject')).toBe(true);
    });

    it('missing description -> 400', async () => {
      const dto = plainToInstance(ConfirmTicketDto, {
        ...validPayload,
        description: undefined,
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors.some((e) => e.property === 'description')).toBe(true);
    });

    it('whitespace-only description -> 400', async () => {
      const dto = plainToInstance(ConfirmTicketDto, {
        ...validPayload,
        description: '   ',
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors.some((e) => e.property === 'description')).toBe(true);
    });

    it('non-UUID conversation_id -> 400', async () => {
      const dto = plainToInstance(ConfirmTicketDto, {
        ...validPayload,
        conversation_id: 'not-a-valid-uuid',
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors.some((e) => e.property === 'conversation_id')).toBe(true);
    });
  });

  describe('ListTicketsDto validation', () => {
    it('valid query passes validation', async () => {
      const dto = plainToInstance(ListTicketsDto, {
        status: 'open',
        page: '2',
        limit: '15',
      });
      const errors = await validate(dto);
      expect(errors).toHaveLength(0);
      expect(dto.page).toBe(2);
      expect(dto.limit).toBe(15);
    });

    it('bad status -> 400', async () => {
      const dto = plainToInstance(ListTicketsDto, {
        status: 'invalid_status',
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors.some((e) => e.property === 'status')).toBe(true);
    });

    it('limit 0 -> 400', async () => {
      const dto = plainToInstance(ListTicketsDto, {
        limit: 0,
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors.some((e) => e.property === 'limit')).toBe(true);
    });

    it('page 0 -> 400', async () => {
      const dto = plainToInstance(ListTicketsDto, {
        page: 0,
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors.some((e) => e.property === 'page')).toBe(true);
    });
  });
});
