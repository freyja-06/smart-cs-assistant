import { Injectable, Logger } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { FindOptionsWhere, Repository } from 'typeorm';
import { BadRequestException, ConflictException, ForbiddenException, NotFoundException } from '@nestjs/common';
import { createHash, randomUUID } from 'node:crypto';
import { ChatMessage, ChatSender, Product, SupportTicket, TicketConfirmation, TicketConfirmationStatus, TicketMessage, TicketStatus, TicketSender, UserRole } from '../../entities/index.js';
import type { JwtUser } from '../auth/auth.types.js';
import { ConversationsService } from '../conversations/conversations.service.js';
import { ConfirmTicketDto, CreateTicketDto, CreateTicketMessageDto, ListMessagesDto, ListTicketsDto, UpdateTicketStatusDto } from './dto/index.js';

export interface ConfirmTicketResponse {
  id: string;
  ticketCode: string;
  status: TicketStatus;
  subject: string;
  createdAt: Date;
}

export interface TicketListItem {
  id: string;
  ticketCode: string;
  conversationId: string | null;
  userId: string;
  productModel: string | null;
  errorCode: string | null;
  subject: string;
  status: TicketStatus;
  createdAt: Date;
  updatedAt: Date;
}

export interface ListTicketsResponse {
  data: TicketListItem[];
  total: number;
}

@Injectable()
export class TicketsService {
  private readonly logger = new Logger(TicketsService.name);

  constructor(
    @InjectRepository(SupportTicket)
    private readonly ticketRepository: Repository<SupportTicket>,
    @InjectRepository(Product)
    private readonly productRepository: Repository<Product>,
    @InjectRepository(TicketMessage)
    private readonly messageRepository: Repository<TicketMessage>,
    @InjectRepository(ChatMessage)
    private readonly chatMessageRepository: Repository<ChatMessage>,
    @InjectRepository(TicketConfirmation)
    private readonly confirmationRepository: Repository<TicketConfirmation>,
    private readonly conversationsService: ConversationsService,
  ) {}

  private getTodayDateStringVietnam(now = new Date()): string {
    const formatter = new Intl.DateTimeFormat('en-US', {
      timeZone: 'Asia/Ho_Chi_Minh',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    });
    const parts = formatter.formatToParts(now);
    const year = parts.find((p) => p.type === 'year')?.value;
    const month = parts.find((p) => p.type === 'month')?.value;
    const day = parts.find((p) => p.type === 'day')?.value;
    return `${year}${month}${day}`;
  }

  async confirm(user: JwtUser, dto: ConfirmTicketDto): Promise<ConfirmTicketResponse> {
    const proposal = await this.confirmationRepository.manager.findOne(ChatMessage, {
      where: { id: dto.proposal_id, sender: ChatSender.ASSISTANT },
      relations: { conversation: true },
    });
    if (!proposal) throw new NotFoundException('Ticket proposal not found');
    const action = proposal.suggestedAction;
    if (action?.action !== 'create_ticket') throw new ConflictException('Message is not a ticket proposal');
    if (proposal.conversation?.userId !== user.id) throw new ForbiddenException('Not your ticket proposal');

    const productModel = dto.product_model?.trim() || null;
    const errorCode = dto.error_code?.trim() || null;
    const description = dto.steps_already_tried
      ? `${dto.description}\n\nCác bước đã thử:\n${dto.steps_already_tried}`
      : dto.description;
    const payload = { subject: dto.subject, description, product_model: productModel, error_code: errorCode };
    const payloadHash = createHash('sha256').update(JSON.stringify(payload)).digest('hex');

    return this.confirmationRepository.manager.transaction(async (manager) => {
      let proof = await manager.findOne(TicketConfirmation, { where: { proposalId: dto.proposal_id }, lock: { mode: 'pessimistic_write' } });
      if (proof) {
        if (proof.payloadHash !== payloadHash) throw new ConflictException('Proposal already confirmed with different payload');
        if (proof.ticketId) return this.toConfirmResponse(await manager.findOneOrFail(SupportTicket, { where: { id: proof.ticketId } }));
      } else {
        proof = manager.create(TicketConfirmation, { proposalId: dto.proposal_id, userId: user.id, conversationId: proposal.conversationId, payload, payloadHash, status: TicketConfirmationStatus.PENDING });
        try { proof = await manager.save(TicketConfirmation, proof); } catch (error) {
          if ((error as any)?.driverError?.code !== '23505') throw error;
          proof = await manager.findOneOrFail(TicketConfirmation, { where: { proposalId: dto.proposal_id }, lock: { mode: 'pessimistic_write' } });
          if (proof.payloadHash !== payloadHash) throw new ConflictException('Proposal already confirmed with different payload');
          if (proof.ticketId) return this.toConfirmResponse(await manager.findOneOrFail(SupportTicket, { where: { id: proof.ticketId } }));
        }
      }
      const product = productModel ? await manager.findOne(Product, { where: { modelCode: productModel } }) : null;
      const prefix = `TK-${this.getTodayDateStringVietnam()}-`;
      const ticketCode = `${prefix}${String((await this.getLastSequence(prefix)) + 1).padStart(3, '0')}`;
      const ticket = await manager.save(SupportTicket, manager.create(SupportTicket, { ticketCode, conversationId: proposal.conversationId, userId: user.id, productId: product?.id ?? null, productModel, errorCode, subject: dto.subject, issueDescription: description, mcpToolLogs: [], status: TicketStatus.OPEN, createdByAi: true }));
      proof.ticketId = ticket.id; proof.status = TicketConfirmationStatus.COMPLETED; await manager.save(TicketConfirmation, proof);
      return this.toConfirmResponse(ticket);
    });
  }

  private toConfirmResponse(saved: SupportTicket): ConfirmTicketResponse {
    return { id: saved.id, ticketCode: saved.ticketCode, status: saved.status, subject: saved.subject, createdAt: saved.createdAt };
  }


  /**
   * Highest NNN already used for `TK-<date>-NNN` (0 if none). Based on the max,
   * not a count, so gaps never make the next code collide with an existing one.
   * Ordered by length first so 1000 sorts after 999.
   */
  private async getLastSequence(prefix: string): Promise<number> {
    const last = await this.ticketRepository
      .createQueryBuilder('t')
      .select('t.ticket_code', 'ticketCode')
      .where('t.ticket_code LIKE :pattern', { pattern: `${prefix}%` })
      .orderBy('LENGTH(t.ticket_code)', 'DESC')
      .addOrderBy('t.ticket_code', 'DESC')
      .limit(1)
      .getRawOne<{ ticketCode?: string; ticketcode?: string }>();
    if (!last) return 0;
    const rawCode = last.ticketCode ?? last.ticketcode;
    if (!rawCode) return 0;
    const seq = Number.parseInt(rawCode.slice(prefix.length), 10);
    return Number.isNaN(seq) ? 0 : seq;
  }

  async createManual(user: JwtUser, dto: CreateTicketDto, idempotencyKey: string): Promise<SupportTicket> {
    const description = dto.steps_already_tried ? `${dto.description}\n\nCác bước đã thử:\n${dto.steps_already_tried}` : dto.description;
    if (description.length > 5000) throw new BadRequestException('Combined description too long');
    const conversationId = dto.conversation_id ?? null;
    if (conversationId) await this.conversationsService.checkOwnership(conversationId, user.id);
    const productModel = dto.product_model?.trim() || null;
    const product = productModel ? await this.productRepository.findOne({where:{modelCode:productModel}}) : null;
    const hash = createHash('sha256').update(JSON.stringify([dto.subject, description, conversationId, productModel, dto.error_code?.trim() || null])).digest('hex');
    const findExisting = () => this.ticketRepository.findOne({where:{userId:user.id, manualIdempotencyKey:idempotencyKey}});
    const checkExisting = (existing: SupportTicket) => { if (existing.manualPayloadHash !== hash) throw new ConflictException('Idempotency key already used'); return existing; };
    const existing = await findExisting();
    if (existing) return checkExisting(existing);
    const ticket = this.ticketRepository.create({ticketCode: `TK-${randomUUID().replaceAll('-', '').slice(0, 24)}`, conversationId, userId:user.id, productId:product?.id ?? null, productModel, errorCode:dto.error_code?.trim() || null, subject:dto.subject, issueDescription:description, mcpToolLogs:[], createdByAi:false, manualIdempotencyKey:idempotencyKey, manualPayloadHash:hash, status:TicketStatus.OPEN});
    try { return await this.ticketRepository.save(ticket); } catch (error) {
      if ((error as any)?.driverError?.code !== '23505' && (error as any)?.code !== '23505') throw error;
      const saved = await findExisting(); if (!saved) throw error; return checkExisting(saved);
    }
  }

  async detail(user: JwtUser, id: string): Promise<SupportTicket> {
    const ticket = await this.ticketRepository.findOne({where:{id}});
    if (!ticket || (user.role === UserRole.USER && ticket.userId !== user.id)) throw new NotFoundException('Ticket not found');
    return ticket;
  }

  async updateStatus(user: JwtUser, id: string, dto: UpdateTicketStatusDto): Promise<SupportTicket> {
    if (user.role !== UserRole.ADMIN) throw new ForbiddenException('Admin only');
    return this.ticketRepository.manager.transaction(async (manager) => {
      const ticket = await manager.findOne(SupportTicket, {where:{id}, lock:{mode:'pessimistic_write'}});
      if (!ticket) throw new NotFoundException('Ticket not found');
      const valid = (ticket.status === TicketStatus.OPEN && dto.status === TicketStatus.IN_PROGRESS) || (ticket.status === TicketStatus.IN_PROGRESS && dto.status === TicketStatus.CLOSED);
      if (!valid) throw new ConflictException('Invalid status transition');
      ticket.status = dto.status; return manager.save(SupportTicket, ticket);
    });
  }

  async messages(user: JwtUser, id: string, query: ListMessagesDto) {
    await this.detail(user, id); const page=query.page ?? 1; const limit=query.limit ?? 20;
    const [data,total]=await this.messageRepository.findAndCount({where:{ticketId:id},order:{createdAt:'DESC',id:'DESC'},skip:(page-1)*limit,take:limit}); return {data,total};
  }

  async sendMessage(user: JwtUser, id: string, dto: CreateTicketMessageDto): Promise<TicketMessage> {
    return this.ticketRepository.manager.transaction(async (manager) => {
      const ticket=await manager.findOne(SupportTicket,{where:{id},lock:{mode:'pessimistic_write'}});
      if (!ticket || (user.role===UserRole.USER && ticket.userId!==user.id)) throw new NotFoundException('Ticket not found');
      if (ticket.status===TicketStatus.CLOSED) throw new ConflictException('Ticket is closed');
      return manager.save(TicketMessage, manager.create(TicketMessage,{ticketId:id,sender:user.role===UserRole.ADMIN?TicketSender.ADMIN:TicketSender.USER,senderUserId:user.id,content:dto.content}));
    });
  }

  async list(
    user: JwtUser,
    query: ListTicketsDto,
  ): Promise<ListTicketsResponse> {
    const page = query.page ?? 1;
    const limit = query.limit ?? 20;

    const where: FindOptionsWhere<SupportTicket> = {};
    if (user.role === UserRole.USER) {
      where.userId = user.id;
    }
    if (query.status) {
      where.status = query.status;
    }

    const [tickets, total] = await this.ticketRepository.findAndCount({
      where,
      order: { createdAt: 'DESC' },
      skip: (page - 1) * limit,
      take: limit,
    });

    return {
      data: tickets.map((t) => ({
        id: t.id,
        ticketCode: t.ticketCode,
        conversationId: t.conversationId,
        userId: t.userId,
        productModel: t.productModel,
        errorCode: t.errorCode,
        subject: t.subject,
        status: t.status,
        createdAt: t.createdAt,
        updatedAt: t.updatedAt,
      })),
      total,
    };
  }
}
