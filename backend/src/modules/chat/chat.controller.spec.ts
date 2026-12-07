import { describe, it, expect, vi, beforeEach } from 'vitest';
import { plainToInstance } from 'class-transformer';
import { validate } from 'class-validator';
import { ForbiddenException, NotFoundException } from '@nestjs/common';
import { Writable } from 'node:stream';
import { ChatController, SSE_KEEPALIVE_INTERVAL_MS } from './chat.controller.js';
import { ChatService } from './chat.service.js';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { RolesGuard } from '../auth/roles.guard.js';
import { ChatStreamDto } from './dto/chat-stream.dto.js';
import {
  ChatConversation,
  ConversationStatus,
  UserRole,
} from '../../entities/index.js';
import type { JwtUser } from '../auth/auth.types.js';

class MockResponse extends Writable {
  statusCode = 200;
  headers: Record<string, string> = {};
  writes: string[] = [];
  headersSent = false;
  override writableFinished = false;

  status(code: number) {
    this.statusCode = code;
    return this;
  }

  setHeader(name: string, val: string) {
    this.headers[name.toLowerCase()] = val;
    return this;
  }

  flushHeaders() {
    this.headersSent = true;
  }

  override _write(
    chunk: any,
    _encoding: BufferEncoding,
    callback: (error?: Error | null) => void,
  ) {
    this.writes.push(chunk.toString());
    callback();
  }

  override end(cb?: () => void): this;
  override end(chunk: any, cb?: () => void): this;
  override end(chunk: any, encoding?: BufferEncoding, cb?: () => void): this;
  override end(
    chunk?: any,
    encodingOrCb?: BufferEncoding | (() => void),
    cb?: () => void,
  ): this {
    super.end(chunk, encodingOrCb as any, cb);
    this.writableFinished = true;
    return this;
  }
}

describe('ChatController', () => {
  let controller: ChatController;
  let service: ChatService;

  const mockUser: JwtUser = {
    id: 'user-uuid-1111',
    email: 'user@example.com',
    role: UserRole.USER,
  };

  const mockService = {
    getOrCreateConversation: vi.fn(),
    saveUserMessageAndGetHistory: vi.fn(),
    callAiStream: vi.fn(),
    saveAssistantMessage: vi.fn(),
    relayAiStream: vi.fn(),
  };

  function createMockResponse(): MockResponse {
    const res = new MockResponse();
    vi.spyOn(res, 'status');
    vi.spyOn(res, 'setHeader');
    vi.spyOn(res, 'flushHeaders');
    vi.spyOn(res, 'end');
    return res;
  }

  beforeEach(() => {
    vi.clearAllMocks();
    mockService.saveAssistantMessage.mockResolvedValue({} as any);
    mockService.relayAiStream.mockImplementation(async (opts) => {
      await ChatService.prototype.relayAiStream.call(mockService, opts);
    });
    service = mockService as unknown as ChatService;
    controller = new ChatController(service);
  });

  describe('metadata', () => {
    it('has JwtAuthGuard at class level and does NOT have RolesGuard', () => {
      const guards = Reflect.getMetadata('__guards__', ChatController);
      expect(guards).toBeDefined();
      expect(guards).toContain(JwtAuthGuard);
      expect(guards).not.toContain(RolesGuard);
    });
  });

  describe('SSE streaming flow', () => {
    it('new conversation -> response headers as listed, first frame is conversation_meta with id + title', async () => {
      const res = createMockResponse();

      const newConv: Partial<ChatConversation> = {
        id: 'conv-new-1234',
        title: 'Tư vấn lỗi máy giặt',
        status: ConversationStatus.ACTIVE,
      };

      mockService.getOrCreateConversation.mockResolvedValue({
        conversation: newConv,
        isNew: true,
      });
      mockService.saveUserMessageAndGetHistory.mockResolvedValue([]);

      const webStream = new ReadableStream({
        start(c) {
          c.enqueue(
            new TextEncoder().encode('event: token\ndata: {"content":"Chào"}\n\n'),
          );
          c.close();
        },
      });

      mockService.callAiStream.mockResolvedValue({
        ok: true,
        status: 200,
        body: webStream,
      });

      await controller.stream(
        mockUser,
        { message: 'Tư vấn lỗi máy giặt' },
        res as any,
      );

      expect(res.status).toHaveBeenCalledWith(200);
      expect(res.headers['content-type']).toBe(
        'text/event-stream; charset=utf-8',
      );
      expect(res.headers['cache-control']).toBe('no-cache, no-transform');
      expect(res.headers['connection']).toBe('keep-alive');
      expect(res.headers['x-accel-buffering']).toBe('no');
      expect(res.flushHeaders).toHaveBeenCalled();

      expect(res.writes[0]).toBe(
        'event: conversation_meta\ndata: {"conversation_id":"conv-new-1234","title":"Tư vấn lỗi máy giặt"}\n\n',
      );
      expect(res.writes).toContain(
        'event: token\ndata: {"content":"Chào"}\n\n',
      );
      expect(res.end).toHaveBeenCalled();
    });

    it('existing conversation -> no conversation_meta frame sent', async () => {
      const res = createMockResponse();

      const existingConv: Partial<ChatConversation> = {
        id: 'conv-existing-1234',
        title: 'Tiêu đề cũ',
        status: ConversationStatus.ACTIVE,
      };

      mockService.getOrCreateConversation.mockResolvedValue({
        conversation: existingConv,
        isNew: false,
      });
      mockService.saveUserMessageAndGetHistory.mockResolvedValue([]);

      const webStream = new ReadableStream({
        start(c) {
          c.close();
        },
      });

      mockService.callAiStream.mockResolvedValue({
        ok: true,
        status: 200,
        body: webStream,
      });

      await controller.stream(
        mockUser,
        {
          conversation_id: 'conv-existing-1234',
          message: 'Tiếp tục hỏi',
        },
        res as any,
      );

      expect(res.status).toHaveBeenCalledWith(200);
      expect(res.flushHeaders).toHaveBeenCalled();
      const hasMeta = res.writes.some((w) => w.includes('conversation_meta'));
      expect(hasMeta).toBe(false);
      expect(res.end).toHaveBeenCalled();
    });

    it('403/404 come back as HTTP status (headers not flushed, no SSE written)', async () => {
      const res403 = createMockResponse();
      mockService.getOrCreateConversation.mockRejectedValue(
        new ForbiddenException('You do not have access to this conversation'),
      );

      await expect(
        controller.stream(
          mockUser,
          { conversation_id: 'conv-other-user', message: 'Hello' },
          res403 as any,
        ),
      ).rejects.toThrow(ForbiddenException);

      expect(res403.flushHeaders).not.toHaveBeenCalled();
      expect(res403.status).not.toHaveBeenCalled();
      expect(res403.writes).toHaveLength(0);

      const res404 = createMockResponse();
      mockService.getOrCreateConversation.mockRejectedValue(
        new NotFoundException('Conversation with ID not-found not found'),
      );

      await expect(
        controller.stream(
          mockUser,
          { conversation_id: 'not-found', message: 'Hello' },
          res404 as any,
        ),
      ).rejects.toThrow(NotFoundException);

      expect(res404.flushHeaders).not.toHaveBeenCalled();
      expect(res404.status).not.toHaveBeenCalled();
      expect(res404.writes).toHaveLength(0);
    });

    it('AI service unreachable -> an error event then stream ends', async () => {
      const res = createMockResponse();

      mockService.getOrCreateConversation.mockResolvedValue({
        conversation: { id: 'conv-1', title: 'T' },
        isNew: false,
      });
      mockService.saveUserMessageAndGetHistory.mockResolvedValue([]);
      mockService.callAiStream.mockRejectedValue(new Error('ECONNREFUSED'));

      await controller.stream(
        mockUser,
        { message: 'Hello' },
        res as any,
      );

      expect(res.writes).toContain(
        'event: error\ndata: {"message":"Dịch vụ AI đang quá tải, vui lòng thử lại sau giây lát."}\n\n',
      );
      expect(res.end).toHaveBeenCalled();
    });

    it('AI service non-2xx -> an error event then stream ends', async () => {
      const res = createMockResponse();

      mockService.getOrCreateConversation.mockResolvedValue({
        conversation: { id: 'conv-1', title: 'T' },
        isNew: false,
      });
      mockService.saveUserMessageAndGetHistory.mockResolvedValue([]);
      mockService.callAiStream.mockResolvedValue({
        ok: false,
        status: 503,
        statusText: 'Service Unavailable',
      });

      await controller.stream(
        mockUser,
        { message: 'Hello' },
        res as any,
      );

      expect(res.writes).toContain(
        'event: error\ndata: {"message":"Dịch vụ AI đang quá tải, vui lòng thử lại sau giây lát."}\n\n',
      );
      expect(res.end).toHaveBeenCalled();
    });

    it('AI service 200 without a body -> an error event then stream ends', async () => {
      const res = createMockResponse();

      mockService.getOrCreateConversation.mockResolvedValue({
        conversation: { id: 'conv-1', title: 'T' },
        isNew: false,
      });
      mockService.saveUserMessageAndGetHistory.mockResolvedValue([]);
      mockService.callAiStream.mockResolvedValue({ ok: true, status: 200, body: null });

      await controller.stream(mockUser, { message: 'Hello' }, res as any);

      expect(res.writes).toContain(
        'event: error\ndata: {"message":"Dịch vụ AI đang quá tải, vui lòng thử lại sau giây lát."}\n\n',
      );
      expect(res.end).toHaveBeenCalled();
      expect(mockService.relayAiStream).not.toHaveBeenCalled();
    });

    it('client close on pending response (res.writableFinished=false) aborts the AI request', async () => {
      const res = createMockResponse();

      mockService.getOrCreateConversation.mockResolvedValue({
        conversation: { id: 'conv-1', title: 'T' },
        isNew: false,
      });
      mockService.saveUserMessageAndGetHistory.mockResolvedValue([]);

      let receivedSignal: AbortSignal | undefined;
      mockService.callAiStream.mockImplementation(
        (_convId, _hist, _q, signal: AbortSignal) => {
          receivedSignal = signal;
          return new Promise((_, reject) => {
            if (signal.aborted) {
              const err = new Error('The operation was aborted');
              err.name = 'AbortError';
              reject(err);
              return;
            }
            signal.addEventListener('abort', () => {
              const err = new Error('The operation was aborted');
              err.name = 'AbortError';
              reject(err);
            });
            // Client drops connection before response finishes
            queueMicrotask(() => {
              expect(res.writableFinished).toBe(false);
              res.emit('close');
            });
          });
        },
      );

      await controller.stream(
        mockUser,
        { message: 'Test message' },
        res as any,
      );

      expect(receivedSignal).toBeDefined();
      expect(receivedSignal?.aborted).toBe(true);
      // Client aborted, so no error frame is sent
      const hasError = res.writes.some((w) => w.includes('event: error'));
      expect(hasError).toBe(false);
    });

    it('client close after response has finished (res.writableFinished=true) does NOT abort', async () => {
      const res = createMockResponse();

      mockService.getOrCreateConversation.mockResolvedValue({
        conversation: { id: 'conv-1', title: 'T' },
        isNew: false,
      });
      mockService.saveUserMessageAndGetHistory.mockResolvedValue([]);

      const webStream = new ReadableStream({
        start(c) {
          c.close();
        },
      });

      let receivedSignal: AbortSignal | undefined;
      mockService.callAiStream.mockImplementation(
        (_convId, _hist, _q, signal: AbortSignal) => {
          receivedSignal = signal;
          return Promise.resolve({
            ok: true,
            status: 200,
            body: webStream,
          });
        },
      );

      await controller.stream(
        mockUser,
        { message: 'Test message' },
        res as any,
      );

      // Response has finished and ended normally
      expect(res.writableFinished).toBe(true);

      // Emitting close after completion should not trigger abort
      res.emit('close');
      expect(receivedSignal?.aborted).toBe(false);
    });

    it('client disconnect during DB steps aborts before calling AI service', async () => {
      const res = createMockResponse();

      mockService.getOrCreateConversation.mockResolvedValue({
        conversation: { id: 'conv-1', title: 'T' },
        isNew: false,
      });

      mockService.saveUserMessageAndGetHistory.mockImplementation(async () => {
        // Disconnect while DB query is running
        res.emit('close');
        return [];
      });

      await controller.stream(
        mockUser,
        { message: 'Test message' },
        res as any,
      );

      // AI service should NOT be called if aborted during DB steps
      expect(mockService.callAiStream).not.toHaveBeenCalled();
    });

    it('disables TCP Nagle and emits SSE keep-alive pings while waiting for AI stream', async () => {
      vi.useFakeTimers();
      try {
        const res = createMockResponse() as MockResponse & {
          socket?: { setNoDelay: ReturnType<typeof vi.fn> };
        };
        res.socket = { setNoDelay: vi.fn() };

        mockService.getOrCreateConversation.mockResolvedValue({
          conversation: { id: 'conv-keepalive', title: 'Keepalive' },
          isNew: false,
        });
        mockService.saveUserMessageAndGetHistory.mockResolvedValue([]);

        let releaseAi!: (value: any) => void;
        mockService.callAiStream.mockImplementation(
          () =>
            new Promise((resolve) => {
              releaseAi = resolve;
            }),
        );

        const streamPromise = controller.stream(
          mockUser,
          { message: 'Slow retrieval' },
          res as any,
        );

        await vi.advanceTimersByTimeAsync(SSE_KEEPALIVE_INTERVAL_MS);
        expect(res.socket.setNoDelay).toHaveBeenCalledWith(true);
        expect(res.writes).toContain(': ping\n\n');

        const webStream = new ReadableStream({
          start(c) {
            c.enqueue(
              new TextEncoder().encode(
                'event: token\ndata: {"content":"Done"}\n\nevent: done\ndata: {"status":"completed"}\n\n',
              ),
            );
            c.close();
          },
        });
        releaseAi({ ok: true, status: 200, body: webStream });
        await streamPromise;

        const pingCountAfterEnd = res.writes.filter(
          (w) => w === ': ping\n\n',
        ).length;
        await vi.advanceTimersByTimeAsync(SSE_KEEPALIVE_INTERVAL_MS * 2);
        expect(res.writes.filter((w) => w === ': ping\n\n')).toHaveLength(
          pingCountAfterEnd,
        );
      } finally {
        vi.useRealTimers();
      }
    });
  });

  describe('ChatStreamDto validation', () => {
    it('rejects whitespace-only message -> 400', async () => {
      const dto = plainToInstance(ChatStreamDto, {
        message: '     ',
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors[0].property).toBe('message');
    });

    it('rejects message longer than 4000 characters -> 400', async () => {
      const dto = plainToInstance(ChatStreamDto, {
        message: 'a'.repeat(4001),
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors[0].property).toBe('message');
    });

    it('rejects non-UUID conversation_id -> 400', async () => {
      const dto = plainToInstance(ChatStreamDto, {
        conversation_id: 'not-a-valid-uuid',
        message: 'Xin chào',
      });
      const errors = await validate(dto);
      expect(errors.length).toBeGreaterThan(0);
      expect(errors[0].property).toBe('conversation_id');
    });

    it('accepts null conversation_id as new conversation', async () => {
      const dto = plainToInstance(ChatStreamDto, {
        conversation_id: null,
        message: 'Xin chào',
      });
      const errors = await validate(dto);
      expect(errors).toHaveLength(0);
      expect(dto.conversation_id).toBeUndefined();
    });

    it('accepts empty string conversation_id as new conversation', async () => {
      const dto = plainToInstance(ChatStreamDto, {
        conversation_id: '',
        message: 'Xin chào',
      });
      const errors = await validate(dto);
      expect(errors).toHaveLength(0);
      expect(dto.conversation_id).toBeUndefined();
    });

    it('accepts blank whitespace conversation_id as new conversation', async () => {
      const dto = plainToInstance(ChatStreamDto, {
        conversation_id: '   ',
        message: 'Xin chào',
      });
      const errors = await validate(dto);
      expect(errors).toHaveLength(0);
      expect(dto.conversation_id).toBeUndefined();
    });

    it('accepts valid UUID conversation_id', async () => {
      const dto = plainToInstance(ChatStreamDto, {
        conversation_id: 'f5d9472e-0a56-4b92-8051-54e7d97bfa92',
        message: 'Xin chào',
      });
      const errors = await validate(dto);
      expect(errors).toHaveLength(0);
      expect(dto.conversation_id).toBe(
        'f5d9472e-0a56-4b92-8051-54e7d97bfa92',
      );
    });
  });
});
