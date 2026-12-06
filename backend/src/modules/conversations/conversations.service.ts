import {
  BadRequestException,
  ForbiddenException,
  Injectable,
  NotFoundException,
} from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import {
  ChatConversation,
  ChatMessage,
  Product,
  ConversationStatus,
} from '../../entities/index.js';
import { DEFAULT_CONVERSATION_TITLE } from './conversations.constants.js';
import {
  CreateConversationDto,
  UpdateConversationDto,
  ConversationResponseDto,
  MessageResponseDto,
} from './dto/index.js';

export { DEFAULT_CONVERSATION_TITLE } from './conversations.constants.js';

@Injectable()
export class ConversationsService {
  constructor(
    @InjectRepository(ChatConversation)
    private readonly conversationRepository: Repository<ChatConversation>,
    @InjectRepository(ChatMessage)
    private readonly messageRepository: Repository<ChatMessage>,
    @InjectRepository(Product)
    private readonly productRepository: Repository<Product>,
  ) {}

  async checkOwnership(id: string, userId: string): Promise<ChatConversation> {
    const conversation = await this.conversationRepository.findOne({
      where: { id },
    });
    if (!conversation) {
      throw new NotFoundException(`Conversation with ID ${id} not found`);
    }
    if (conversation.userId !== userId) {
      throw new ForbiddenException(
        'You do not have access to this conversation',
      );
    }
    return conversation;
  }

  async getConversationForUser(
    id: string,
    userId: string,
  ): Promise<ChatConversation> {
    return this.checkOwnership(id, userId);
  }

  async findAll(userId: string): Promise<ConversationResponseDto[]> {
    const conversations = await this.conversationRepository.find({
      where: { userId },
      order: { updatedAt: 'DESC' },
    });
    return conversations.map((c) => this.toConversationResponseDto(c));
  }

  async create(
    userId: string,
    dto: CreateConversationDto,
  ): Promise<ConversationResponseDto> {
    let productId: string | null = null;
    if (dto.productId) {
      const product = await this.productRepository.findOne({
        where: { id: dto.productId },
      });
      if (!product) {
        throw new BadRequestException('Product not found');
      }
      productId = product.id;
    }

    const title =
      dto.title && dto.title.trim().length > 0
        ? dto.title.trim()
        : DEFAULT_CONVERSATION_TITLE;

    const conversation = this.conversationRepository.create({
      userId,
      title,
      productId,
      status: ConversationStatus.ACTIVE,
    });

    const saved = await this.conversationRepository.save(conversation);
    return this.toConversationResponseDto(saved);
  }

  async getMessages(id: string, userId: string): Promise<MessageResponseDto[]> {
    await this.checkOwnership(id, userId);

    const messages = await this.messageRepository.find({
      where: { conversationId: id },
      order: { createdAt: 'ASC' },
    });

    return messages.map((m) => this.toMessageResponseDto(m));
  }

  async update(
    id: string,
    userId: string,
    dto: UpdateConversationDto,
  ): Promise<ConversationResponseDto> {
    const conversation = await this.checkOwnership(id, userId);

    const trimmedTitle = dto.title ? dto.title.trim() : '';
    if (!trimmedTitle) {
      throw new BadRequestException('title must not be empty');
    }

    conversation.title = trimmedTitle;
    const updated = await this.conversationRepository.save(conversation);
    return this.toConversationResponseDto(updated);
  }

  async remove(id: string, userId: string): Promise<void> {
    await this.checkOwnership(id, userId);

    await this.conversationRepository.manager.transaction(
      async (transactionalEntityManager) => {
        await transactionalEntityManager.delete(ChatMessage, {
          conversationId: id,
        });
        await transactionalEntityManager.delete(ChatConversation, { id });
      },
    );
  }

  private toConversationResponseDto(
    conversation: ChatConversation,
  ): ConversationResponseDto {
    return {
      id: conversation.id,
      userId: conversation.userId,
      title: conversation.title,
      status: conversation.status,
      productId: conversation.productId ?? null,
      createdAt: conversation.createdAt,
      updatedAt: conversation.updatedAt,
    };
  }

  private toMessageResponseDto(message: ChatMessage): MessageResponseDto {
    return {
      id: message.id,
      conversationId: message.conversationId,
      sender: message.sender,
      content: message.content,
      citations: message.citations ?? [],
      safetyWarning: message.safetyWarning ?? null,
      suggestedAction: message.suggestedAction ?? null,
      createdAt: message.createdAt,
    };
  }
}
