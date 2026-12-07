import { Injectable, Logger } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { InjectRepository } from '@nestjs/typeorm';
import { FindOptionsWhere, Not, Repository } from 'typeorm';
import {
  ChatConversation,
  ChatMessage,
  ChatSender,
  ConversationStatus,
} from '../../entities/index.js';
import type { JwtUser } from '../auth/auth.types.js';
import { ConversationsService } from '../conversations/conversations.service.js';
import { ChatStreamDto } from './dto/index.js';
import { parseSseStream, SseStreamInput } from '../../common/sse.js';
import { normalizeTicketAction, normalizeToolLogs, McpToolLog } from './ticket-metadata.js';

export interface ChatHistoryItem {
  role: 'user' | 'assistant';
  content: string;
}

export interface SaveAssistantMessageParams {
  conversationId: string;
  content: string;
  citations?: Record<string, unknown>[];
  safetyWarning?: string | null;
  suggestedAction?: Record<string, unknown> | null;
  mcpToolLogs?: McpToolLog[];
}

export interface RelayAiStreamOptions {
  conversationId: string;
  body: SseStreamInput;
  write: (frame: string) => void;
  end?: () => void;
  signal?: AbortSignal;
}

@Injectable()
export class ChatService {
  private readonly logger = new Logger(ChatService.name);

  constructor(
    @InjectRepository(ChatConversation)
    private readonly conversationRepository: Repository<ChatConversation>,
    @InjectRepository(ChatMessage)
    private readonly messageRepository: Repository<ChatMessage>,
    private readonly conversationsService: ConversationsService,
    private readonly configService: ConfigService,
  ) {}

  private getAiServiceBaseUrl(): string {
    return (
      this.configService.get<string>('AI_SERVICE_URL') ||
      'http://localhost:8000'
    ).replace(/\/+$/, '');
  }

  async getOrCreateConversation(
    user: JwtUser,
    dto: ChatStreamDto,
  ): Promise<{ conversation: ChatConversation; isNew: boolean }> {
    if (dto.conversation_id) {
      const conversation = await this.conversationsService.checkOwnership(
        dto.conversation_id,
        user.id,
      );
      return { conversation, isNew: false };
    }

    const title = dto.message.slice(0, 50);
    const created = this.conversationRepository.create({
      userId: user.id,
      title,
      status: ConversationStatus.ACTIVE,
    });
    const conversation = await this.conversationRepository.save(created);
    return { conversation, isNew: true };
  }

  async saveUserMessage(
    conversationId: string,
    message: string,
  ): Promise<ChatMessage> {
    return this.conversationRepository.manager.transaction(
      async (manager) => {
        const userMessage = manager.create(ChatMessage, {
          conversationId,
          sender: ChatSender.USER,
          content: message,
          citations: [],
        });
        const saved = await manager.save(ChatMessage, userMessage);
        await manager.update(ChatConversation, conversationId, {
          updatedAt: new Date(),
        });
        return saved;
      },
    );
  }

  async getHistory(
    conversationId: string,
    excludeMessageId?: string,
  ): Promise<ChatHistoryItem[]> {
    const where: FindOptionsWhere<ChatMessage> = { conversationId };
    if (excludeMessageId) {
      where.id = Not(excludeMessageId);
    }

    const messages = await this.messageRepository.find({
      where,
      order: { createdAt: 'DESC', id: 'DESC' },
      take: 9,
      select: {
        id: true,
        sender: true,
        content: true,
      },
    });

    return messages.reverse().map((m) => ({
      role: m.sender as 'user' | 'assistant',
      content: m.content,
    }));
  }

  async saveUserMessageAndGetHistory(
    conversationId: string,
    message: string,
  ): Promise<ChatHistoryItem[]> {
    const userMessage = await this.saveUserMessage(conversationId, message);
    return this.getHistory(conversationId, userMessage.id);
  }

  async callAiStream(
    conversationId: string,
    history: ChatHistoryItem[],
    query: string,
    signal?: AbortSignal,
  ): Promise<globalThis.Response> {
    const url = `${this.getAiServiceBaseUrl()}/api/v1/chat/stream`;
    const secret = this.configService.get<string>('TICKET_DISPATCH_SECRET');
    return fetch(url, {
      method: 'POST',
      redirect: 'error',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        ...(secret && /^[!-~]+$/.test(secret) ? { Authorization: `Bearer ${secret}` } : {}),
      },
      body: JSON.stringify({
        conversation_id: conversationId,
        history,
        query,
      }),
      signal,
    });
  }

  async saveAssistantMessage(
    params: SaveAssistantMessageParams,
  ): Promise<ChatMessage> {
    return this.conversationRepository.manager.transaction(
      async (manager) => {
        const validatedAction = normalizeTicketAction(params.suggestedAction, 'pending-proposal');
        let suggestedAction: Record<string, unknown> | null = null;
        if (validatedAction) {
          const { proposal_id: _proposalId, ...draft } = validatedAction;
          suggestedAction = draft;
        }
        const assistantMessage = manager.create(ChatMessage, {
          conversationId: params.conversationId,
          sender: ChatSender.ASSISTANT,
          content: params.content,
          citations: params.citations ?? [],
          safetyWarning: params.safetyWarning ?? null,
          suggestedAction,
          mcpToolLogs: params.mcpToolLogs ?? [],
        });
        const saved = await manager.save(ChatMessage, assistantMessage);
        if (saved?.suggestedAction?.action === 'create_ticket') {
          saved.suggestedAction = {
            ...saved.suggestedAction,
            proposal_id: saved.id,
          };
          await manager.update(ChatMessage, saved.id, { suggestedAction: saved.suggestedAction as any });
        }
        await manager.update(ChatConversation, params.conversationId, {
          updatedAt: new Date(),
        });
        return saved;
      },
    );
  }

  async relayAiStream(options: RelayAiStreamOptions): Promise<void> {
    const { conversationId, body, write, end, signal } = options;

    if (signal?.aborted) {
      return;
    }

    let accumulatedContent = '';
    let citations: Record<string, unknown>[] = [];
    let safetyWarning: string | null = null;
    let suggestedAction: Record<string, unknown> | null = null;
    let mcpToolLogs: McpToolLog[] = [];
    let completed = false;
    let hasError = false;

    for await (const frame of parseSseStream(body)) {
      if (signal?.aborted) {
        return;
      }

      const { event, data } = frame;

      if (event === 'token') {
        const content =
          typeof data?.content === 'string'
            ? data.content
            : typeof data?.token === 'string'
              ? data.token
              : '';
        if (content) {
          accumulatedContent += content;
          write(`event: token\ndata: ${JSON.stringify({ content })}\n\n`);
        }
      } else if (event === 'citation') {
        if (Array.isArray(data?.citations)) {
          citations = data.citations;
        }
        write(`event: citation\ndata: ${JSON.stringify(data)}\n\n`);
      } else if (event === 'safety_warning') {
        safetyWarning = data?.safety_warning ?? null;
        write(`event: safety_warning\ndata: ${JSON.stringify(data)}\n\n`);
      } else if (event === 'suggested_action') {
        suggestedAction = data;
      } else if (event === 'mcp_tool_logs') {
        mcpToolLogs = normalizeToolLogs(data);
      } else if (event === 'error') {
        hasError = true;
        write(`event: error\ndata: ${JSON.stringify(data)}\n\n`);
        end?.();
        return;
      } else if (event === 'done') {
        completed = true;
        try {
          const saved = await this.saveAssistantMessage({
            conversationId,
            content: accumulatedContent,
            citations,
            safetyWarning,
            suggestedAction,
            mcpToolLogs,
          });
          if (signal?.aborted) {
            return;
          }
          if (saved?.suggestedAction) {
            write(`event: suggested_action\ndata: ${JSON.stringify(saved.suggestedAction)}\n\n`);
          }
          write('event: done\ndata: {"status":"completed"}\n\n');
          end?.();
        } catch (saveErr) {
          this.logger.error(`Failed to save assistant message: ${saveErr}`);
          if (signal?.aborted) {
            return;
          }
          write('event: error\ndata: {"message":"Lưu tin nhắn thất bại"}\n\n');
          end?.();
        }
        return;
      }
    }

    if (signal?.aborted) {
      return;
    }

    if (!completed && !hasError) {
      write(
        'event: error\ndata: {"message":"Dịch vụ AI đang quá tải, vui lòng thử lại sau giây lát."}\n\n',
      );
      end?.();
    }
  }
}
