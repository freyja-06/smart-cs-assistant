import { Injectable } from '@nestjs/common';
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

export interface ChatHistoryItem {
  role: 'user' | 'assistant';
  content: string;
}

@Injectable()
export class ChatService {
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
    const userMessage = this.messageRepository.create({
      conversationId,
      sender: ChatSender.USER,
      content: message,
      citations: [],
    });
    const saved = await this.messageRepository.save(userMessage);
    await this.conversationRepository.update(conversationId, {
      updatedAt: new Date(),
    });
    return saved;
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
    return fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({
        conversation_id: conversationId,
        history,
        query,
      }),
      signal,
    });
  }
}
