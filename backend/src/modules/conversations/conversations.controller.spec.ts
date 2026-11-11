import { describe, it, expect, vi, beforeEach } from 'vitest';
import { plainToInstance } from 'class-transformer';
import { validate } from 'class-validator';
import { ConversationsController } from './conversations.controller.js';
import { ConversationsService } from './conversations.service.js';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { RolesGuard } from '../auth/roles.guard.js';
import { CreateConversationDto } from './dto/create-conversation.dto.js';
import { UpdateConversationDto } from './dto/update-conversation.dto.js';
import {
  ConversationStatus,
  ChatSender,
  UserRole,
} from '../../entities/enums.js';
import type { JwtUser } from '../auth/auth.types.js';

describe('ConversationsController', () => {
  let controller: ConversationsController;
  let service: ConversationsService;

  const mockUser: JwtUser = {
    id: 'user-uuid-1111',
    email: 'user@example.com',
    role: UserRole.USER,
  };

  const mockService = {
    findAll: vi.fn(),
    create: vi.fn(),
    getMessages: vi.fn(),
    update: vi.fn(),
    remove: vi.fn(),
  };

  beforeEach(() => {
    vi.clearAllMocks();
    service = mockService as unknown as ConversationsService;
    controller = new ConversationsController(service);
  });

  describe('metadata', () => {
    it('has JwtAuthGuard at class level and does NOT have RolesGuard', () => {
      const guards = Reflect.getMetadata('__guards__', ConversationsController);
      expect(guards).toBeDefined();
      expect(guards).toContain(JwtAuthGuard);
      expect(guards).not.toContain(RolesGuard);
    });
  });

  describe('endpoints delegation', () => {
    it('findAll delegates to service.findAll with user.id', async () => {
      const expected = [
        {
          id: 'conv-1',
          userId: mockUser.id,
          title: 'Title',
          status: ConversationStatus.ACTIVE,
          productId: null,
          createdAt: new Date(),
          updatedAt: new Date(),
        },
      ];
      mockService.findAll.mockResolvedValue(expected);

      const result = await controller.findAll(mockUser);
      expect(service.findAll).toHaveBeenCalledWith(mockUser.id);
      expect(result).toBe(expected);
    });

    it('create delegates to service.create with user.id and createDto', async () => {
      const dto: CreateConversationDto = {
        title: 'New conversation',
        productId: 'a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11',
      };
      const expected = {
        id: 'conv-1',
        userId: mockUser.id,
        title: 'New conversation',
        status: ConversationStatus.ACTIVE,
        productId: dto.productId ?? null,
        createdAt: new Date(),
        updatedAt: new Date(),
      };
      mockService.create.mockResolvedValue(expected);

      const result = await controller.create(mockUser, dto);
      expect(service.create).toHaveBeenCalledWith(mockUser.id, dto);
      expect(result).toBe(expected);
    });

    it('getMessages delegates to service.getMessages with id and user.id', async () => {
      const convId = 'conv-uuid-1';
      const expected = [
        {
          id: 'msg-1',
          conversationId: convId,
          sender: ChatSender.USER,
          content: 'Hello',
          citations: [],
          safetyWarning: null,
          suggestedAction: null,
          createdAt: new Date(),
        },
      ];
      mockService.getMessages.mockResolvedValue(expected);

      const result = await controller.getMessages(convId, mockUser);
      expect(service.getMessages).toHaveBeenCalledWith(convId, mockUser.id);
      expect(result).toBe(expected);
    });

    it('update delegates to service.update with id, user.id and updateDto', async () => {
      const convId = 'conv-uuid-1';
      const dto: UpdateConversationDto = { title: 'Renamed Title' };
      const expected = {
        id: convId,
        userId: mockUser.id,
        title: 'Renamed Title',
        status: ConversationStatus.ACTIVE,
        productId: null,
        createdAt: new Date(),
        updatedAt: new Date(),
      };
      mockService.update.mockResolvedValue(expected);

      const result = await controller.update(convId, mockUser, dto);
      expect(service.update).toHaveBeenCalledWith(convId, mockUser.id, dto);
      expect(result).toBe(expected);
    });

    it('remove delegates to service.remove with id and user.id', async () => {
      const convId = 'conv-uuid-1';
      mockService.remove.mockResolvedValue(undefined);

      await controller.remove(convId, mockUser);
      expect(service.remove).toHaveBeenCalledWith(convId, mockUser.id);
    });
  });

  describe('DTO validation', () => {
    describe('CreateConversationDto', () => {
      it('validates a valid CreateConversationDto with title and productId', async () => {
        const dto = plainToInstance(CreateConversationDto, {
          title: 'Tư vấn điều hòa',
          productId: 'a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11',
        });
        const errors = await validate(dto);
        expect(errors).toHaveLength(0);
        expect(dto.title).toBe('Tư vấn điều hòa');
        expect(dto.productId).toBe('a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11');
      });

      it('validates an empty CreateConversationDto (all optional)', async () => {
        const dto = plainToInstance(CreateConversationDto, {});
        const errors = await validate(dto);
        expect(errors).toHaveLength(0);
      });

      it('transforms empty string productId to undefined', async () => {
        const dto = plainToInstance(CreateConversationDto, {
          title: 'Hello',
          productId: '   ',
        });
        const errors = await validate(dto);
        expect(errors).toHaveLength(0);
        expect(dto.productId).toBeUndefined();
      });

      it('rejects invalid productId (non-UUID)', async () => {
        const dto = plainToInstance(CreateConversationDto, {
          productId: 'invalid-not-a-uuid',
        });
        const errors = await validate(dto);
        expect(errors).toHaveLength(1);
        expect(errors[0].property).toBe('productId');
      });

      it('rejects title longer than 255 characters', async () => {
        const dto = plainToInstance(CreateConversationDto, {
          title: 'A'.repeat(256),
        });
        const errors = await validate(dto);
        expect(errors).toHaveLength(1);
        expect(errors[0].property).toBe('title');
      });
    });

    describe('UpdateConversationDto', () => {
      it('validates a valid UpdateConversationDto', async () => {
        const dto = plainToInstance(UpdateConversationDto, {
          title: 'Tiêu đề mới',
        });
        const errors = await validate(dto);
        expect(errors).toHaveLength(0);
        expect(dto.title).toBe('Tiêu đề mới');
      });

      it('rejects missing title', async () => {
        const dto = plainToInstance(UpdateConversationDto, {});
        const errors = await validate(dto);
        expect(errors.length).toBeGreaterThan(0);
        expect(errors[0].property).toBe('title');
      });

      it('rejects blank / whitespace-only PATCH title', async () => {
        const dto = plainToInstance(UpdateConversationDto, {
          title: '    ',
        });
        const errors = await validate(dto);
        expect(errors.length).toBeGreaterThan(0);
        expect(errors[0].property).toBe('title');
      });

      it('rejects empty string PATCH title', async () => {
        const dto = plainToInstance(UpdateConversationDto, {
          title: '',
        });
        const errors = await validate(dto);
        expect(errors.length).toBeGreaterThan(0);
        expect(errors[0].property).toBe('title');
      });

      it('rejects title longer than 255 characters in UpdateConversationDto', async () => {
        const dto = plainToInstance(UpdateConversationDto, {
          title: 'A'.repeat(256),
        });
        const errors = await validate(dto);
        expect(errors).toHaveLength(1);
        expect(errors[0].property).toBe('title');
      });
    });
  });
});
