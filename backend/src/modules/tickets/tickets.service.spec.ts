import { describe, it, expect, beforeEach, vi } from 'vitest';
import { Test, TestingModule } from '@nestjs/testing';
import { getRepositoryToken } from '@nestjs/typeorm';
import { ForbiddenException, NotFoundException } from '@nestjs/common';
import { QueryFailedError } from 'typeorm';
import { TicketsService } from './tickets.service.js';
import {
  Product,
  SupportTicket,
  TicketStatus,
  UserRole,
} from '../../entities/index.js';
import { ConversationsService } from '../conversations/conversations.service.js';
import type { JwtUser } from '../auth/auth.types.js';

describe('TicketsService', () => {
  let service: TicketsService;

  const mockUser: JwtUser = {
    id: 'user-uuid-1111',
    email: 'user@example.com',
    role: UserRole.USER,
  };

  const mockAdmin: JwtUser = {
    id: 'admin-uuid-9999',
    email: 'admin@example.com',
    role: UserRole.ADMIN,
  };

  let mockTicketRepo: {
    create: ReturnType<typeof vi.fn>;
    save: ReturnType<typeof vi.fn>;
    count: ReturnType<typeof vi.fn>;
    findAndCount: ReturnType<typeof vi.fn>;
    metadata: any;
  };

  let mockProductRepo: {
    findOne: ReturnType<typeof vi.fn>;
  };

  let mockConversationsService: {
    checkOwnership: ReturnType<typeof vi.fn>;
  };

  beforeEach(async () => {
    mockTicketRepo = {
      create: vi.fn((data) => ({
        id: 'ticket-uuid-1234',
        createdAt: new Date('2026-11-12T10:00:00Z'),
        updatedAt: new Date('2026-11-12T10:00:00Z'),
        ...data,
      })),
      save: vi.fn((ticket) =>
        Promise.resolve({
          id: 'ticket-uuid-1234',
          createdAt: new Date('2026-11-12T10:00:00Z'),
          updatedAt: new Date('2026-11-12T10:00:00Z'),
          ...ticket,
        }),
      ),
      count: vi.fn().mockResolvedValue(0),
      findAndCount: vi.fn().mockResolvedValue([[], 0]),
      metadata: {
        uniques: [{ name: 'UQ_support_tickets_ticket_code', columns: [{ propertyName: 'ticketCode' }] }],
      },
    };

    mockProductRepo = {
      findOne: vi.fn().mockResolvedValue(null),
    };

    mockConversationsService = {
      checkOwnership: vi.fn().mockResolvedValue({ id: 'conv-uuid-1111', userId: mockUser.id }),
    };

    const module: TestingModule = await Test.createTestingModule({
      providers: [
        TicketsService,
        {
          provide: getRepositoryToken(SupportTicket),
          useValue: mockTicketRepo,
        },
        {
          provide: getRepositoryToken(Product),
          useValue: mockProductRepo,
        },
        {
          provide: ConversationsService,
          useValue: mockConversationsService,
        },
      ],
    }).compile();

    service = module.get<TicketsService>(TicketsService);
  });

  describe('confirm', () => {
    it('creates an open ticket owned by the caller with subject/description/logs', async () => {
      mockProductRepo.findOne.mockResolvedValue({
        id: 'prod-uuid-1',
        modelCode: 'T2310VBTN',
      });

      const res = await service.confirm(mockUser, {
        conversation_id: 'conv-uuid-1111',
        product_model: 'T2310VBTN',
        error_code: 'OE',
        subject: 'Máy giặt LG lỗi OE',
        description: 'Đã vệ sinh lưới lọc cặn nhưng máy vẫn báo OE',
        mcp_tool_logs: ['lookup_error_code(OE)'],
      });

      expect(mockConversationsService.checkOwnership).toHaveBeenCalledWith(
        'conv-uuid-1111',
        mockUser.id,
      );
      expect(mockTicketRepo.create).toHaveBeenCalledWith(
        expect.objectContaining({
          userId: mockUser.id,
          conversationId: 'conv-uuid-1111',
          subject: 'Máy giặt LG lỗi OE',
          issueDescription: 'Đã vệ sinh lưới lọc cặn nhưng máy vẫn báo OE',
          productModel: 'T2310VBTN',
          productId: 'prod-uuid-1',
          errorCode: 'OE',
          status: TicketStatus.OPEN,
          createdByAi: true,
          mcpToolLogs: ['lookup_error_code(OE)'],
        }),
      );
      expect(res).toEqual({
        id: 'ticket-uuid-1234',
        ticketCode: expect.stringMatching(/^TK-\d{8}-001$/),
        status: TicketStatus.OPEN,
        subject: 'Máy giặt LG lỗi OE',
        createdAt: expect.any(Date),
      });
    });

    it('known model -> productId set', async () => {
      mockProductRepo.findOne.mockResolvedValue({
        id: 'product-uuid-known',
        modelCode: 'FV1409S4W',
      });

      await service.confirm(mockUser, {
        conversation_id: 'conv-uuid-1111',
        product_model: 'FV1409S4W',
        subject: 'Lỗi động cơ',
        description: 'Mô tả',
      });

      expect(mockProductRepo.findOne).toHaveBeenCalledWith({
        where: { modelCode: 'FV1409S4W' },
      });
      expect(mockTicketRepo.create).toHaveBeenCalledWith(
        expect.objectContaining({
          productId: 'product-uuid-known',
          productModel: 'FV1409S4W',
        }),
      );
    });

    it('unknown or missing model -> productId null and productModel kept', async () => {
      // Unknown model
      mockProductRepo.findOne.mockResolvedValue(null);

      await service.confirm(mockUser, {
        conversation_id: 'conv-uuid-1111',
        product_model: 'UNKNOWN-MODEL-XYZ',
        subject: 'Sự cố máy lạnh',
        description: 'Không mát',
      });

      expect(mockTicketRepo.create).toHaveBeenCalledWith(
        expect.objectContaining({
          productId: null,
          productModel: 'UNKNOWN-MODEL-XYZ',
        }),
      );

      // Missing model
      await service.confirm(mockUser, {
        conversation_id: 'conv-uuid-1111',
        subject: 'Không có model',
        description: 'Mô tả sự cố chung',
      });

      expect(mockTicketRepo.create).toHaveBeenCalledWith(
        expect.objectContaining({
          productId: null,
          productModel: null,
        }),
      );
    });

    it('other users conversation -> 403 Forbidden', async () => {
      mockConversationsService.checkOwnership.mockRejectedValue(
        new ForbiddenException('You do not have access to this conversation'),
      );

      await expect(
        service.confirm(mockUser, {
          conversation_id: 'conv-other-user',
          subject: 'Test',
          description: 'Desc',
        }),
      ).rejects.toThrow(ForbiddenException);

      expect(mockTicketRepo.create).not.toHaveBeenCalled();
    });

    it('unknown conversation -> 404 Not Found', async () => {
      mockConversationsService.checkOwnership.mockRejectedValue(
        new NotFoundException('Conversation not found'),
      );

      await expect(
        service.confirm(mockUser, {
          conversation_id: 'conv-non-existent',
          subject: 'Test',
          description: 'Desc',
        }),
      ).rejects.toThrow(NotFoundException);

      expect(mockTicketRepo.create).not.toHaveBeenCalled();
    });

    it('ticketCode format TK-YYYYMMDD-001, second ticket same day -> -002', async () => {
      mockTicketRepo.count.mockResolvedValueOnce(0);

      const first = await service.confirm(mockUser, {
        conversation_id: 'conv-uuid-1111',
        subject: 'First ticket',
        description: 'Desc 1',
      });

      expect(first.ticketCode).toMatch(/^TK-\d{8}-001$/);

      mockTicketRepo.count.mockResolvedValueOnce(1);

      const second = await service.confirm(mockUser, {
        conversation_id: 'conv-uuid-1111',
        subject: 'Second ticket',
        description: 'Desc 2',
      });

      expect(second.ticketCode).toMatch(/^TK-\d{8}-002$/);
    });

    it('retries up to 3 times on unique violation', async () => {
      mockTicketRepo.count.mockResolvedValue(0);

      const queryError = new QueryFailedError('query', [], new Error('duplicate key'));
      (queryError as any).driverError = {
        code: '23505',
        constraint: 'UQ_support_tickets_ticket_code',
      };

      // Fails on attempt 0, succeeds on attempt 1
      mockTicketRepo.save
        .mockRejectedValueOnce(queryError)
        .mockResolvedValueOnce({
          id: 'ticket-retry-success',
          ticketCode: 'TK-20261112-002',
          status: TicketStatus.OPEN,
          subject: 'Retry ticket',
          createdAt: new Date(),
        });

      const res = await service.confirm(mockUser, {
        conversation_id: 'conv-uuid-1111',
        subject: 'Retry ticket',
        description: 'Desc',
      });

      expect(res.id).toBe('ticket-retry-success');
      expect(mockTicketRepo.save).toHaveBeenCalledTimes(2);
    });
  });

  describe('list', () => {
    const sampleTickets = [
      {
        id: 't-1',
        conversationId: 'c-1',
        userId: mockUser.id,
        productModel: 'WM-1',
        errorCode: 'OE',
        subject: 'Subj 1',
        status: TicketStatus.OPEN,
        createdAt: new Date('2026-11-12T10:00:00Z'),
        updatedAt: new Date('2026-11-12T10:00:00Z'),
      },
      {
        id: 't-2',
        conversationId: 'c-2',
        userId: 'other-user-uuid',
        productModel: 'AC-1',
        errorCode: 'CH05',
        subject: 'Subj 2',
        status: TicketStatus.CLOSED,
        createdAt: new Date('2026-11-12T09:00:00Z'),
        updatedAt: new Date('2026-11-12T09:00:00Z'),
      },
    ];

    it('user sees only own tickets', async () => {
      mockTicketRepo.findAndCount.mockResolvedValueOnce([[sampleTickets[0]], 1]);

      const result = await service.list(mockUser, {});

      expect(mockTicketRepo.findAndCount).toHaveBeenCalledWith({
        where: { userId: mockUser.id },
        order: { createdAt: 'DESC' },
        skip: 0,
        take: 20,
      });
      expect(result.total).toBe(1);
      expect(result.data).toHaveLength(1);
      expect(result.data[0].userId).toBe(mockUser.id);
    });

    it('admin sees all tickets across users', async () => {
      mockTicketRepo.findAndCount.mockResolvedValueOnce([sampleTickets, 2]);

      const result = await service.list(mockAdmin, {});

      expect(mockTicketRepo.findAndCount).toHaveBeenCalledWith({
        where: {},
        order: { createdAt: 'DESC' },
        skip: 0,
        take: 20,
      });
      expect(result.total).toBe(2);
      expect(result.data).toHaveLength(2);
    });

    it('status filter applied', async () => {
      mockTicketRepo.findAndCount.mockResolvedValueOnce([[sampleTickets[0]], 1]);

      await service.list(mockAdmin, { status: TicketStatus.OPEN });

      expect(mockTicketRepo.findAndCount).toHaveBeenCalledWith({
        where: { status: TicketStatus.OPEN },
        order: { createdAt: 'DESC' },
        skip: 0,
        take: 20,
      });
    });

    it('page/limit -> skip/take and total', async () => {
      mockTicketRepo.findAndCount.mockResolvedValueOnce([[], 50]);

      const result = await service.list(mockAdmin, { page: 3, limit: 10 });

      expect(mockTicketRepo.findAndCount).toHaveBeenCalledWith({
        where: {},
        order: { createdAt: 'DESC' },
        skip: 20,
        take: 10,
      });
      expect(result.total).toBe(50);
    });
  });
});
