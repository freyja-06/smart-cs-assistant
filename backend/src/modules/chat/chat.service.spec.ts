import { describe, it, expect, beforeEach, vi, afterEach } from 'vitest';
import { Test, TestingModule } from '@nestjs/testing';
import { getRepositoryToken } from '@nestjs/typeorm';
import { ConfigService } from '@nestjs/config';
import { ForbiddenException, NotFoundException } from '@nestjs/common';
import { Not } from 'typeorm';
import {
  ChatConversation,
  ChatMessage,
  ChatSender,
  ConversationStatus,
} from '../../entities/index.js';
import { ConversationsService } from '../conversations/conversations.service.js';
import { ChatService } from './chat.service.js';
import type { JwtUser } from '../auth/auth.types.js';
import { UserRole } from '../../entities/enums.js';

describe('ChatService', () => {
  let service: ChatService;

  const mockUser: JwtUser = {
    id: 'user-uuid-1111',
    email: 'user@example.com',
    role: UserRole.USER,
  };

  const otherUser: JwtUser = {
    id: 'user-uuid-2222',
    email: 'other@example.com',
    role: UserRole.USER,
  };

  let mockConversationRepo: {
    create: ReturnType<typeof vi.fn>;
    save: ReturnType<typeof vi.fn>;
    update: ReturnType<typeof vi.fn>;
    manager: {
      transaction: ReturnType<typeof vi.fn>;
    };
  };

  let mockTransactionalManager: {
    create: ReturnType<typeof vi.fn>;
    save: ReturnType<typeof vi.fn>;
    update: ReturnType<typeof vi.fn>;
  };

  let mockMessageRepo: {
    create: ReturnType<typeof vi.fn>;
    save: ReturnType<typeof vi.fn>;
    find: ReturnType<typeof vi.fn>;
  };

  let mockConversationsService: {
    checkOwnership: ReturnType<typeof vi.fn>;
  };

  let mockConfigService: {
    get: ReturnType<typeof vi.fn>;
  };

  let originalFetch: typeof globalThis.fetch;
  let mockFetch: ReturnType<typeof vi.fn>;

  beforeEach(async () => {
    originalFetch = globalThis.fetch;
    mockFetch = vi.fn();
    globalThis.fetch = mockFetch;

    mockTransactionalManager = {
      create: vi.fn((_entity, data) => ({
        id: 'msg-assistant-uuid',
        ...data,
      })),
      save: vi.fn((_entity, data) => Promise.resolve(data)),
      update: vi.fn().mockResolvedValue({ affected: 1 }),
    };

    mockConversationRepo = {
      create: vi.fn((data) => ({
        id: 'conv-new-uuid',
        ...data,
      })),
      save: vi.fn((conv) => Promise.resolve({ id: 'conv-new-uuid', ...conv })),
      update: vi.fn().mockResolvedValue({ affected: 1 }),
      manager: {
        transaction: vi.fn(async (cb) => cb(mockTransactionalManager)),
      },
    };

    mockMessageRepo = {
      create: vi.fn((data) => ({
        id: 'msg-new-uuid',
        ...data,
      })),
      save: vi.fn((msg) => Promise.resolve({ id: 'msg-new-uuid', ...msg })),
      find: vi.fn().mockResolvedValue([]),
    };

    mockConversationsService = {
      checkOwnership: vi.fn(),
    };

    mockConfigService = {
      get: vi.fn((key: string) => {
        if (key === 'AI_SERVICE_URL') return 'http://ai-service:8000';
        return undefined;
      }),
    };

    const module: TestingModule = await Test.createTestingModule({
      providers: [
        ChatService,
        {
          provide: getRepositoryToken(ChatConversation),
          useValue: mockConversationRepo,
        },
        {
          provide: getRepositoryToken(ChatMessage),
          useValue: mockMessageRepo,
        },
        {
          provide: ConversationsService,
          useValue: mockConversationsService,
        },
        {
          provide: ConfigService,
          useValue: mockConfigService,
        },
      ],
    }).compile();

    service = module.get<ChatService>(ChatService);
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  describe('getOrCreateConversation', () => {
    it('no conversation_id -> conversation created for caller, title = first 50 chars of the message', async () => {
      const longMessage =
        '12345678901234567890123456789012345678901234567890EXTRA_CHARS_BEYOND_FIFTY';

      const result = await service.getOrCreateConversation(mockUser, {
        message: longMessage,
      });

      expect(mockConversationsService.checkOwnership).not.toHaveBeenCalled();
      expect(mockConversationRepo.create).toHaveBeenCalledWith({
        userId: mockUser.id,
        title: longMessage.slice(0, 50),
        status: ConversationStatus.ACTIVE,
      });
      expect(mockConversationRepo.save).toHaveBeenCalled();
      expect(result.isNew).toBe(true);
      expect(result.conversation.title).toHaveLength(50);
      expect(result.conversation.title).toBe(longMessage.slice(0, 50));
    });

    it('existing conversation_id of another user -> 403; NO message saved, NO AI call', async () => {
      mockConversationsService.checkOwnership.mockRejectedValue(
        new ForbiddenException('You do not have access to this conversation'),
      );

      await expect(
        service.getOrCreateConversation(otherUser, {
          conversation_id: 'conv-user-1',
          message: 'Tin nhắn bảo mật',
        }),
      ).rejects.toThrow(ForbiddenException);

      expect(mockConversationsService.checkOwnership).toHaveBeenCalledWith(
        'conv-user-1',
        otherUser.id,
      );
      expect(mockConversationRepo.manager.transaction).not.toHaveBeenCalled();
      expect(mockTransactionalManager.save).not.toHaveBeenCalled();
      expect(mockFetch).not.toHaveBeenCalled();
    });

    it('unknown conversation_id -> 404; NO message saved, NO AI call', async () => {
      mockConversationsService.checkOwnership.mockRejectedValue(
        new NotFoundException(
          'Conversation with ID non-existent-id not found',
        ),
      );

      await expect(
        service.getOrCreateConversation(mockUser, {
          conversation_id: 'non-existent-id',
          message: 'Xin chào',
        }),
      ).rejects.toThrow(NotFoundException);

      expect(mockConversationsService.checkOwnership).toHaveBeenCalledWith(
        'non-existent-id',
        mockUser.id,
      );
      expect(mockConversationRepo.manager.transaction).not.toHaveBeenCalled();
      expect(mockTransactionalManager.save).not.toHaveBeenCalled();
      expect(mockFetch).not.toHaveBeenCalled();
    });
  });

  describe('saveUserMessage & saveUserMessageAndGetHistory', () => {
    it('user message saved (sender user, citations: []) and bumps conversation updatedAt', async () => {
      const convId = 'conv-existing-1';
      const messageContent = 'Máy giặt báo lỗi OE xử lý thế nào?';

      const savedMessage = await service.saveUserMessage(
        convId,
        messageContent,
      );

      // message insert and updatedAt bump happen in the same transaction
      expect(mockConversationRepo.manager.transaction).toHaveBeenCalledTimes(1);
      expect(mockTransactionalManager.create).toHaveBeenCalledWith(ChatMessage, {
        conversationId: convId,
        sender: ChatSender.USER,
        content: messageContent,
        citations: [],
      });
      expect(mockTransactionalManager.save).toHaveBeenCalled();
      expect(mockTransactionalManager.update).toHaveBeenCalledWith(
        ChatConversation,
        convId,
        { updatedAt: expect.any(Date) },
      );
      expect(savedMessage.sender).toBe(ChatSender.USER);
      expect(savedMessage.citations).toEqual([]);
    });

    it('saveUserMessageAndGetHistory saves user message BEFORE querying history with excludeId', async () => {
      const convId = 'conv-history-test';
      const messageContent = 'Câu hỏi mới nhất';

      mockTransactionalManager.save.mockResolvedValue({
        id: 'msg-just-saved',
        conversationId: convId,
        sender: ChatSender.USER,
        content: messageContent,
      });

      mockMessageRepo.find.mockResolvedValue([
        { id: 'm1', sender: ChatSender.USER, content: 'Tin cũ' },
      ]);

      const history = await service.saveUserMessageAndGetHistory(
        convId,
        messageContent,
      );

      expect(mockTransactionalManager.save).toHaveBeenCalled();
      expect(mockMessageRepo.find).toHaveBeenCalledWith(
        expect.objectContaining({
          where: {
            conversationId: convId,
            id: Not('msg-just-saved'),
          },
        }),
      );
      expect(history).toEqual([{ role: 'user', content: 'Tin cũ' }]);
    });
  });

  describe('history retrieval', () => {
    it('history: at most 9 items, oldest -> newest, excludes current message, roles mapped from sender', async () => {
      const convId = 'conv-with-history';
      const currentUserMessageId = 'msg-current';

      // 10 previous messages in descending order (newest first)
      const mockDbMessages: Partial<ChatMessage>[] = [
        { id: 'm10', sender: ChatSender.ASSISTANT, content: 'Tư vấn bước 5' },
        { id: 'm9', sender: ChatSender.USER, content: 'Tôi đã kiểm tra ống' },
        { id: 'm8', sender: ChatSender.ASSISTANT, content: 'Tư vấn bước 4' },
        { id: 'm7', sender: ChatSender.USER, content: 'Bơm vẫn không chạy' },
        { id: 'm6', sender: ChatSender.ASSISTANT, content: 'Tư vấn bước 3' },
        { id: 'm5', sender: ChatSender.USER, content: 'Đã tháo lọc cặn' },
        { id: 'm4', sender: ChatSender.ASSISTANT, content: 'Tư vấn bước 2' },
        { id: 'm3', sender: ChatSender.USER, content: 'Lưới lọc rất bẩn' },
        { id: 'm2', sender: ChatSender.ASSISTANT, content: 'Tư vấn bước 1' },
      ];

      mockMessageRepo.find.mockResolvedValue(mockDbMessages);

      const history = await service.getHistory(convId, currentUserMessageId);

      expect(mockMessageRepo.find).toHaveBeenCalledWith({
        where: {
          conversationId: convId,
          id: Not(currentUserMessageId),
        },
        order: { createdAt: 'DESC', id: 'DESC' },
        take: 9,
        select: {
          id: true,
          sender: true,
          content: true,
        },
      });

      expect(history).toHaveLength(9);
      // reversed order: oldest first (m2) -> newest (m10)
      expect(history[0]).toEqual({
        role: 'assistant',
        content: 'Tư vấn bước 1',
      });
      expect(history[history.length - 1]).toEqual({
        role: 'assistant',
        content: 'Tư vấn bước 5',
      });
      expect(history[1]).toEqual({
        role: 'user',
        content: 'Lưới lọc rất bẩn',
      });
    });
  });

  describe('AI service upstream request', () => {
    it('AI request body is exactly { conversation_id, history, query }', async () => {
      const convId = 'conv-ai-test';
      const history = [{ role: 'user' as const, content: 'Trước đó' }];
      const queryMessage = 'Câu hỏi hiện tại';

      mockFetch.mockResolvedValue(
        new Response('ai-stream-data', { status: 200 }),
      );

      await service.callAiStream(convId, history, queryMessage);

      expect(mockFetch).toHaveBeenCalledTimes(1);
      const [calledUrl, calledOptions] = mockFetch.mock.calls[0];
      expect(calledUrl).toBe('http://ai-service:8000/api/v1/chat/stream');
      expect(calledOptions.method).toBe('POST');
      expect(calledOptions.headers).toEqual({
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      });

      const parsedBody = JSON.parse(calledOptions.body);
      expect(Object.keys(parsedBody).sort()).toEqual(
        ['conversation_id', 'history', 'query'].sort(),
      );
      expect(parsedBody).toEqual({
        conversation_id: convId,
        history: [{ role: 'user', content: 'Trước đó' }],
        query: queryMessage,
      });
    });
  });

  describe('relayAiStream', () => {
    async function* makeStream(frames: string[]) {
      for (const frame of frames) {
        yield frame;
      }
    }

    it('relays tokens + citation + safety_warning + suggested_action + done; persists assistant message before done', async () => {
      const writes: string[] = [];
      const endFn = vi.fn();

      const frames = [
        'event: token\ndata: {"content":"Chào"}\n\n',
        'event: token\ndata: {"content":" bạn!"}\n\n',
        'event: citation\ndata: {"citations":[{"file_name":"HDSD.pdf","page_number":5}]}\n\n',
        'event: safety_warning\ndata: {"safety_warning":"Rút phích cắm trước khi sửa"}\n\n',
        'event: suggested_action\ndata: {"action":"create_ticket","payload":{"subject":"Lỗi","description":"Không chạy","product_model":"WM1"}}\n\n',
        'event: mcp_tool_logs\ndata: {"logs":[{"tool":"propose_support_ticket","status":"ok"}]}\n\n',
        'event: done\ndata: {"status":"completed"}\n\n',
      ];

      await service.relayAiStream({
        conversationId: 'conv-test-123',
        body: makeStream(frames),
        write: (f) => writes.push(f),
        end: endFn,
      });

      // 4 kinds of frames forwarded in order, then done LAST
      expect(writes).toEqual([
        'event: token\ndata: {"content":"Chào"}\n\n',
        'event: token\ndata: {"content":" bạn!"}\n\n',
        'event: citation\ndata: {"citations":[{"file_name":"HDSD.pdf","page_number":5}]}\n\n',
        'event: safety_warning\ndata: {"safety_warning":"Rút phích cắm trước khi sửa"}\n\n',
        'event: suggested_action\ndata: {"action":"create_ticket","payload":{"subject":"Lỗi","description":"Không chạy","product_model":"WM1"},"proposal_id":"msg-assistant-uuid"}\n\n',
        'event: done\ndata: {"status":"completed"}\n\n',
      ]);
      expect(endFn).toHaveBeenCalledTimes(1);

      // Verify transaction save
      expect(mockConversationRepo.manager.transaction).toHaveBeenCalledTimes(1);
      expect(mockTransactionalManager.create).toHaveBeenCalledWith(
        ChatMessage,
        {
          conversationId: 'conv-test-123',
          sender: ChatSender.ASSISTANT,
          content: 'Chào bạn!',
          citations: [{ file_name: 'HDSD.pdf', page_number: 5 }],
          safetyWarning: 'Rút phích cắm trước khi sửa',
          suggestedAction: {
            action: 'create_ticket',
            payload: { subject: 'Lỗi', description: 'Không chạy', product_model: 'WM1' },
          },
          mcpToolLogs: [{ tool: 'propose_support_ticket', status: 'ok' }],
        },
      );
      expect(mockTransactionalManager.save).toHaveBeenCalled();
      expect(mockTransactionalManager.update).toHaveBeenCalledWith(
        ChatConversation,
        'conv-test-123',
        {
          updatedAt: expect.any(Date),
        },
      );
    });

    it('done is written only after the save resolved', async () => {
      const writes: string[] = [];
      let resolveSave!: () => void;
      const savePromise = new Promise<any>((resolve) => {
        resolveSave = resolve;
      });

      mockTransactionalManager.save.mockImplementation(() => savePromise);

      const frames = [
        'event: token\ndata: {"content":"Data"}\n\n',
        'event: done\ndata: {"status":"completed"}\n\n',
      ];

      const relayPromise = service.relayAiStream({
        conversationId: 'conv-delayed',
        body: makeStream(frames),
        write: (f) => writes.push(f),
      });

      // Allow microtasks to execute up to the save point
      await new Promise((r) => setTimeout(r, 10));

      // Before save resolved, done MUST NOT be in writes
      expect(writes).toEqual(['event: token\ndata: {"content":"Data"}\n\n']);

      // Resolve the save
      resolveSave();
      await relayPromise;

      // After save resolved, done frame is written
      expect(writes).toContain('event: done\ndata: {"status":"completed"}\n\n');
    });

    it('save rejects -> client gets error "Lưu tin nhắn thất bại", no done', async () => {
      const writes: string[] = [];
      const endFn = vi.fn();
      mockConversationRepo.manager.transaction.mockRejectedValue(
        new Error('Database connection lost'),
      );

      const frames = [
        'event: token\ndata: {"content":"Hi"}\n\n',
        'event: done\ndata: {"status":"completed"}\n\n',
      ];

      await service.relayAiStream({
        conversationId: 'conv-fail',
        body: makeStream(frames),
        write: (f) => writes.push(f),
        end: endFn,
      });

      expect(writes).toContain(
        'event: error\ndata: {"message":"Lưu tin nhắn thất bại"}\n\n',
      );
      expect(writes).not.toContain('event: done\ndata: {"status":"completed"}\n\n');
      expect(endFn).toHaveBeenCalled();
    });

    it('AI error frame -> forwarded, nothing saved, no done', async () => {
      const writes: string[] = [];
      const endFn = vi.fn();

      const frames = [
        'event: token\ndata: {"content":"Starting"}\n\n',
        'event: error\ndata: {"message":"AI internal failure"}\n\n',
      ];

      await service.relayAiStream({
        conversationId: 'conv-err',
        body: makeStream(frames),
        write: (f) => writes.push(f),
        end: endFn,
      });

      expect(writes).toEqual([
        'event: token\ndata: {"content":"Starting"}\n\n',
        'event: error\ndata: {"message":"AI internal failure"}\n\n',
      ]);
      expect(mockConversationRepo.manager.transaction).not.toHaveBeenCalled();
      expect(writes).not.toContain('event: done\ndata: {"status":"completed"}\n\n');
      expect(endFn).toHaveBeenCalled();
    });

    it('stream ends without done -> error, nothing saved', async () => {
      const writes: string[] = [];
      const endFn = vi.fn();

      const frames = [
        'event: token\ndata: {"content":"Incomplete answer..."}\n\n',
      ];

      await service.relayAiStream({
        conversationId: 'conv-incomplete',
        body: makeStream(frames),
        write: (f) => writes.push(f),
        end: endFn,
      });

      expect(writes).toEqual([
        'event: token\ndata: {"content":"Incomplete answer..."}\n\n',
        'event: error\ndata: {"message":"Dịch vụ AI đang quá tải, vui lòng thử lại sau giây lát."}\n\n',
      ]);
      expect(mockConversationRepo.manager.transaction).not.toHaveBeenCalled();
      expect(endFn).toHaveBeenCalled();
    });

    it('unknown event (timing) not forwarded', async () => {
      const writes: string[] = [];

      const frames = [
        'event: timing\ndata: {"duration_ms":340}\n\n',
        'event: token\ndata: {"content":"OK"}\n\n',
        'event: done\ndata: {"status":"completed"}\n\n',
      ];

      await service.relayAiStream({
        conversationId: 'conv-timing',
        body: makeStream(frames),
        write: (f) => writes.push(f),
      });

      expect(writes).toEqual([
        'event: token\ndata: {"content":"OK"}\n\n',
        'event: done\ndata: {"status":"completed"}\n\n',
      ]);
      expect(writes.some((w) => w.includes('timing'))).toBe(false);
    });

    it('aborted mid-stream -> nothing saved, stops writing', async () => {
      const writes: string[] = [];
      const abortController = new AbortController();

      async function* streamWithAbort() {
        yield 'event: token\ndata: {"content":"First"}\n\n';
        abortController.abort();
        yield 'event: token\ndata: {"content":"Second"}\n\n';
        yield 'event: done\ndata: {"status":"completed"}\n\n';
      }

      await service.relayAiStream({
        conversationId: 'conv-aborted',
        body: streamWithAbort(),
        write: (f) => writes.push(f),
        signal: abortController.signal,
      });

      expect(writes).toEqual(['event: token\ndata: {"content":"First"}\n\n']);
      expect(mockConversationRepo.manager.transaction).not.toHaveBeenCalled();
    });

    it('metadata missing -> saved with citations: [], safetyWarning: null, suggestedAction: null', async () => {
      const writes: string[] = [];

      const frames = [
        'event: token\ndata: {"content":"No metadata"}\n\n',
        'event: done\ndata: {"status":"completed"}\n\n',
      ];

      await service.relayAiStream({
        conversationId: 'conv-no-meta',
        body: makeStream(frames),
        write: (f) => writes.push(f),
      });

      expect(mockTransactionalManager.create).toHaveBeenCalledWith(
        ChatMessage,
        {
          conversationId: 'conv-no-meta',
          sender: ChatSender.ASSISTANT,
          content: 'No metadata',
          citations: [],
          safetyWarning: null,
          suggestedAction: null,
          mcpToolLogs: [],
        },
      );
      expect(writes).toContain('event: done\ndata: {"status":"completed"}\n\n');
    });

    it('normalizes duplicated token/content payload to { content } and skips empty tokens', async () => {
      const writes: string[] = [];

      const frames = [
        'event: token\ndata: {"content":"Xin","token":"Xin"}\n\n',
        'event: token\ndata: {"content":"","token":""}\n\n',
        'event: token\ndata: {"token":" chào"}\n\n',
        'event: done\ndata: {"status":"completed"}\n\n',
      ];

      await service.relayAiStream({
        conversationId: 'conv-norm',
        body: makeStream(frames),
        write: (f) => writes.push(f),
      });

      expect(writes).toEqual([
        'event: token\ndata: {"content":"Xin"}\n\n',
        'event: token\ndata: {"content":" chào"}\n\n',
        'event: done\ndata: {"status":"completed"}\n\n',
      ]);
      expect(mockTransactionalManager.create).toHaveBeenCalledWith(
        ChatMessage,
        expect.objectContaining({ content: 'Xin chào' }),
      );
    });
  });
});
