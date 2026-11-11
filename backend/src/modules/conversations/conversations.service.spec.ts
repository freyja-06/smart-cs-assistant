import { describe, it, expect, beforeEach, vi } from 'vitest';
import { Test, TestingModule } from '@nestjs/testing';
import { getRepositoryToken } from '@nestjs/typeorm';
import {
  BadRequestException,
  ForbiddenException,
  NotFoundException,
} from '@nestjs/common';
import {
  ChatConversation,
  ChatMessage,
  Product,
  ConversationStatus,
  ChatSender,
} from '../../entities/index.js';
import {
  ConversationsService,
  DEFAULT_CONVERSATION_TITLE,
} from './conversations.service.js';

describe('ConversationsService', () => {
  let service: ConversationsService;

  const userA = 'user-uuid-1111';
  const userB = 'user-uuid-2222';
  const convId = 'conv-uuid-1234';
  const prodId = 'prod-uuid-5678';

  let mockConversationRepo: {
    find: ReturnType<typeof vi.fn>;
    findOne: ReturnType<typeof vi.fn>;
    create: ReturnType<typeof vi.fn>;
    save: ReturnType<typeof vi.fn>;
    manager: {
      transaction: ReturnType<typeof vi.fn>;
    };
  };

  let mockMessageRepo: {
    find: ReturnType<typeof vi.fn>;
  };

  let mockProductRepo: {
    findOne: ReturnType<typeof vi.fn>;
  };

  let mockTransactionalManager: {
    delete: ReturnType<typeof vi.fn>;
  };

  beforeEach(async () => {
    mockTransactionalManager = {
      delete: vi.fn().mockResolvedValue({ affected: 1 }),
    };

    mockConversationRepo = {
      find: vi.fn(),
      findOne: vi.fn(),
      create: vi.fn((dto) => ({
        id: convId,
        createdAt: new Date('2026-11-11T08:00:00.000Z'),
        updatedAt: new Date('2026-11-11T08:00:00.000Z'),
        ...dto,
      })),
      save: vi.fn((entity) =>
        Promise.resolve({
          id: entity.id || convId,
          createdAt: entity.createdAt || new Date('2026-11-11T08:00:00.000Z'),
          updatedAt: new Date('2026-11-11T08:00:00.000Z'),
          ...entity,
        }),
      ),
      manager: {
        transaction: vi.fn(async (cb) => cb(mockTransactionalManager)),
      },
    };

    mockMessageRepo = {
      find: vi.fn(),
    };

    mockProductRepo = {
      findOne: vi.fn(),
    };

    const module: TestingModule = await Test.createTestingModule({
      providers: [
        ConversationsService,
        {
          provide: getRepositoryToken(ChatConversation),
          useValue: mockConversationRepo,
        },
        {
          provide: getRepositoryToken(ChatMessage),
          useValue: mockMessageRepo,
        },
        {
          provide: getRepositoryToken(Product),
          useValue: mockProductRepo,
        },
      ],
    }).compile();

    service = module.get<ConversationsService>(ConversationsService);
  });

  describe('findAll', () => {
    it("returns only the caller's conversations, newest-updated first", async () => {
      const mockList: ChatConversation[] = [
        {
          id: 'conv-1',
          userId: userA,
          title: 'Hội thoại 1',
          status: ConversationStatus.ACTIVE,
          productId: prodId,
          createdAt: new Date('2026-11-11T08:00:00Z'),
          updatedAt: new Date('2026-11-11T09:00:00Z'),
          user: null as any,
          product: null as any,
          messages: [],
        },
        {
          id: 'conv-2',
          userId: userA,
          title: 'Hội thoại 2',
          status: ConversationStatus.ACTIVE,
          productId: null,
          createdAt: new Date('2026-11-11T07:00:00Z'),
          updatedAt: new Date('2026-11-11T07:30:00Z'),
          user: null as any,
          product: null as any,
          messages: [],
        },
      ];
      mockConversationRepo.find.mockResolvedValue(mockList);

      const result = await service.findAll(userA);

      expect(mockConversationRepo.find).toHaveBeenCalledWith({
        where: { userId: userA },
        order: { updatedAt: 'DESC' },
      });
      expect(result).toHaveLength(2);
      expect(result[0].id).toBe('conv-1');
      expect(result[0].userId).toBe(userA);
      expect(result[0].productId).toBe(prodId);
      expect(result[1].productId).toBeNull();
    });
  });

  describe('create', () => {
    it('sets default title when missing or blank; owner = caller, status = active', async () => {
      const resultMissing = await service.create(userA, {});
      expect(mockConversationRepo.create).toHaveBeenCalledWith({
        userId: userA,
        title: DEFAULT_CONVERSATION_TITLE,
        productId: null,
        status: ConversationStatus.ACTIVE,
      });
      expect(resultMissing.title).toBe(DEFAULT_CONVERSATION_TITLE);
      expect(resultMissing.userId).toBe(userA);
      expect(resultMissing.status).toBe(ConversationStatus.ACTIVE);

      const resultBlank = await service.create(userA, { title: '   ' });
      expect(resultBlank.title).toBe(DEFAULT_CONVERSATION_TITLE);
    });

    it('keeps trimmed custom title when provided', async () => {
      const result = await service.create(userA, {
        title: '  Tư vấn máy giặt LG  ',
      });
      expect(mockConversationRepo.create).toHaveBeenCalledWith({
        userId: userA,
        title: 'Tư vấn máy giặt LG',
        productId: null,
        status: ConversationStatus.ACTIVE,
      });
      expect(result.title).toBe('Tư vấn máy giặt LG');
    });

    it('throws BadRequestException(400) when productId is unknown', async () => {
      mockProductRepo.findOne.mockResolvedValue(null);

      await expect(
        service.create(userA, {
          title: 'Test',
          productId: 'non-existent-product',
        }),
      ).rejects.toThrow(BadRequestException);
      await expect(
        service.create(userA, {
          title: 'Test',
          productId: 'non-existent-product',
        }),
      ).rejects.toThrow('Product not found');
    });

    it('associates productId when valid product exists', async () => {
      mockProductRepo.findOne.mockResolvedValue({
        id: prodId,
        name: 'Máy giặt LG',
      });

      const result = await service.create(userA, {
        title: 'Valid Product Chat',
        productId: prodId,
      });

      expect(mockProductRepo.findOne).toHaveBeenCalledWith({
        where: { id: prodId },
      });
      expect(mockConversationRepo.create).toHaveBeenCalledWith({
        userId: userA,
        title: 'Valid Product Chat',
        productId: prodId,
        status: ConversationStatus.ACTIVE,
      });
      expect(result.productId).toBe(prodId);
    });
  });

  describe('getMessages', () => {
    it('throws 404 NotFoundException if conversation does not exist', async () => {
      mockConversationRepo.findOne.mockResolvedValue(null);

      await expect(service.getMessages(convId, userA)).rejects.toThrow(
        NotFoundException,
      );
      await expect(service.getMessages(convId, userA)).rejects.toThrow(
        `Conversation with ID ${convId} not found`,
      );
    });

    it('throws 403 ForbiddenException if conversation belongs to another user', async () => {
      mockConversationRepo.findOne.mockResolvedValue({
        id: convId,
        userId: userB,
      });

      await expect(service.getMessages(convId, userA)).rejects.toThrow(
        ForbiddenException,
      );
      await expect(service.getMessages(convId, userA)).rejects.toThrow(
        'You do not have access to this conversation',
      );
    });

    it('returns messages oldest first incl. citations / safetyWarning / suggestedAction', async () => {
      mockConversationRepo.findOne.mockResolvedValue({
        id: convId,
        userId: userA,
      });

      const mockMessages: ChatMessage[] = [
        {
          id: 'msg-1',
          conversationId: convId,
          sender: ChatSender.USER,
          content: 'Lỗi OE máy giặt',
          citations: [],
          safetyWarning: null,
          suggestedAction: null,
          createdAt: new Date('2026-11-11T08:00:10.000Z'),
          conversation: null as any,
        },
        {
          id: 'msg-2',
          conversationId: convId,
          sender: ChatSender.ASSISTANT,
          content: 'Lỗi OE biểu thị...',
          citations: [
            {
              fileName: 'HDSD.pdf',
              pageNumber: 18,
              docType: 'manual',
              snippet: 'Mã OE: Nước không thoát',
            },
          ],
          safetyWarning: 'Ngắt nguồn điện trước khi thao tác',
          suggestedAction: {
            action: 'create_ticket',
            payload: { errorCode: 'OE' },
          },
          createdAt: new Date('2026-11-11T08:00:15.000Z'),
          conversation: null as any,
        },
      ];
      mockMessageRepo.find.mockResolvedValue(mockMessages);

      const result = await service.getMessages(convId, userA);

      expect(mockMessageRepo.find).toHaveBeenCalledWith({
        where: { conversationId: convId },
        order: { createdAt: 'ASC' },
      });
      expect(result).toHaveLength(2);
      expect(result[0].sender).toBe(ChatSender.USER);
      expect(result[0].citations).toEqual([]);
      expect(result[0].safetyWarning).toBeNull();
      expect(result[0].suggestedAction).toBeNull();

      expect(result[1].sender).toBe(ChatSender.ASSISTANT);
      expect(result[1].citations).toHaveLength(1);
      expect(result[1].safetyWarning).toBe(
        'Ngắt nguồn điện trước khi thao tác',
      );
      expect(result[1].suggestedAction).toEqual({
        action: 'create_ticket',
        payload: { errorCode: 'OE' },
      });
    });
  });

  describe('update (rename)', () => {
    it('throws 404 when conversation does not exist', async () => {
      mockConversationRepo.findOne.mockResolvedValue(null);

      await expect(
        service.update(convId, userA, { title: 'New Title' }),
      ).rejects.toThrow(NotFoundException);
    });

    it("throws 403 when updating other user's conversation", async () => {
      mockConversationRepo.findOne.mockResolvedValue({
        id: convId,
        userId: userB,
      });

      await expect(
        service.update(convId, userA, { title: 'New Title' }),
      ).rejects.toThrow(ForbiddenException);
    });

    it('throws 400 BadRequestException when title is whitespace only', async () => {
      mockConversationRepo.findOne.mockResolvedValue({
        id: convId,
        userId: userA,
        title: 'Old Title',
      });

      await expect(
        service.update(convId, userA, { title: '   ' }),
      ).rejects.toThrow(BadRequestException);
    });

    it('successfully renames title and returns updated conversation', async () => {
      const existingConv = {
        id: convId,
        userId: userA,
        title: 'Old Title',
        status: ConversationStatus.ACTIVE,
        productId: null,
        createdAt: new Date('2026-11-11T08:00:00Z'),
        updatedAt: new Date('2026-11-11T08:00:00Z'),
      };
      mockConversationRepo.findOne.mockResolvedValue(existingConv);

      const result = await service.update(convId, userA, {
        title: '  Renamed Title  ',
      });

      expect(existingConv.title).toBe('Renamed Title');
      expect(mockConversationRepo.save).toHaveBeenCalledWith(existingConv);
      expect(result.title).toBe('Renamed Title');
    });
  });

  describe('remove (delete)', () => {
    it('throws 404 when conversation does not exist', async () => {
      mockConversationRepo.findOne.mockResolvedValue(null);

      await expect(service.remove(convId, userA)).rejects.toThrow(
        NotFoundException,
      );
    });

    it("throws 403 when deleting other user's conversation", async () => {
      mockConversationRepo.findOne.mockResolvedValue({
        id: convId,
        userId: userB,
      });

      await expect(service.remove(convId, userA)).rejects.toThrow(
        ForbiddenException,
      );
    });

    it('removes conversation and its messages within a transaction', async () => {
      mockConversationRepo.findOne.mockResolvedValue({
        id: convId,
        userId: userA,
      });

      await service.remove(convId, userA);

      expect(mockConversationRepo.manager.transaction).toHaveBeenCalled();
      expect(mockTransactionalManager.delete).toHaveBeenCalledWith(
        ChatMessage,
        {
          conversationId: convId,
        },
      );
      expect(mockTransactionalManager.delete).toHaveBeenCalledWith(
        ChatConversation,
        { id: convId },
      );
    });
  });

  describe('checkOwnership', () => {
    it('returns conversation if caller owns it', async () => {
      const mockConv = { id: convId, userId: userA };
      mockConversationRepo.findOne.mockResolvedValue(mockConv);

      const result = await service.checkOwnership(convId, userA);
      expect(result).toBe(mockConv);
    });

    it('throws 404 if not found', async () => {
      mockConversationRepo.findOne.mockResolvedValue(null);

      await expect(service.checkOwnership(convId, userA)).rejects.toThrow(
        NotFoundException,
      );
    });

    it('throws 403 if user does not match', async () => {
      mockConversationRepo.findOne.mockResolvedValue({
        id: convId,
        userId: userB,
      });

      await expect(service.checkOwnership(convId, userA)).rejects.toThrow(
        ForbiddenException,
      );
    });
  });
});
