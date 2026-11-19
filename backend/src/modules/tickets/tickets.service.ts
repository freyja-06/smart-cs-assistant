import { BadRequestException, ConflictException, ForbiddenException, Injectable, NotFoundException, Optional, ServiceUnavailableException } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { EntityManager, FindOptionsWhere, Repository } from 'typeorm';
import { createHash, randomUUID } from 'node:crypto';
import { ChatMessage, ChatSender, Product, SupportTicket, TicketConfirmation, TicketConfirmationStatus, TicketMessage, TicketStatus, TicketSender, UserRole } from '../../entities/index.js';
import type { JwtUser } from '../auth/auth.types.js';
import { ConversationsService } from '../conversations/conversations.service.js';
import { ConfirmTicketDto, CreateTicketDto, CreateTicketMessageDto, ListMessagesDto, ListTicketsDto, UpdateTicketStatusDto } from './dto/index.js';
import { TicketDispatch } from './ticket-dispatch.js';
import { PublicTicket, toPublicTicket } from './ticket-response.js';
import { normalizeTicketAction, normalizeToolLogs } from '../chat/ticket-metadata.js';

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
    @Optional() private readonly ticketDispatch?: TicketDispatch,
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
    const payloadHash = this.confirmationPayloadHash(dto);
    const proof = await this.confirmationRepository.manager.transaction(async (manager) => {
      const where = { proposalId: dto.proposal_id };
      let current = await manager.findOneBy(TicketConfirmation, where);
      if (!current) {
        const proposal = await manager.findOne(ChatMessage, {
          where: { id: dto.proposal_id, sender: ChatSender.ASSISTANT },
          relations: { conversation: true },
        });
        if (!proposal) throw new NotFoundException('Ticket proposal not found');
        if (proposal.conversation?.userId !== user.id) throw new ForbiddenException('Not your ticket proposal');
        if (
          !normalizeTicketAction(proposal.suggestedAction, proposal.id)
          || proposal.suggestedAction?.proposal_id !== proposal.id
        ) {
          throw new ConflictException('Message is not a ticket proposal');
        }
        const payload = this.confirmationPayload(dto, normalizeToolLogs({ logs: proposal.mcpToolLogs }));
        await manager.createQueryBuilder().insert().into(TicketConfirmation).values({
          proposalId: dto.proposal_id,
          userId: user.id,
          conversationId: proposal.conversationId,
          payload: payload as any,
          payloadHash,
        }).orIgnore().execute();
        current = await manager.findOneByOrFail(TicketConfirmation, where);
      }
      if (current.userId !== user.id) throw new ForbiddenException('Not your ticket proposal');
      if (current.status === TicketConfirmationStatus.PENDING && current.payloadHash !== payloadHash) {
        throw new ConflictException('Proposal already confirmed with different payload');
      }
      return current;
    });

    let ticketId = proof.ticketId;
    if (proof.status === TicketConfirmationStatus.PENDING) {
      if (!this.ticketDispatch) throw new ServiceUnavailableException('Ticket execution is unavailable');
      await this.ticketDispatch.dispatch(proof.confirmationId);
      const completed = await this.confirmationRepository.findOneBy({ confirmationId: proof.confirmationId });
      ticketId = completed?.status === TicketConfirmationStatus.COMPLETED ? completed.ticketId : null;
      if (!ticketId) throw new ServiceUnavailableException('Ticket execution did not complete');
    }
    if (!ticketId) throw new NotFoundException('Confirmed ticket not found');
    const ticket = await this.ticketRepository.findOneBy({ id: ticketId, userId: user.id });
    if (!ticket) throw new NotFoundException('Confirmed ticket not found');
    return this.toConfirmResponse(ticket);
  }

  private confirmationPayloadHash(dto: ConfirmTicketDto): string {
    const { subject, description, product_model, error_code } = this.confirmationPayload(dto);
    return createHash('sha256').update(JSON.stringify({ subject, description, product_model, error_code })).digest('hex');
  }

  private confirmationPayload(dto: ConfirmTicketDto, mcpToolLogs: Array<{ tool: string; status: string }> = []) {
    const productModel = dto.product_model?.trim() || null;
    const errorCode = dto.error_code?.trim() || null;
    const description = dto.steps_already_tried
      ? `${dto.description}\n\nCác bước đã thử:\n${dto.steps_already_tried}`
      : dto.description;
    if (description.length > 5000) throw new BadRequestException('Combined description too long');
    return { subject: dto.subject, description, product_model: productModel, error_code: errorCode, mcp_tool_logs: mcpToolLogs };
  }

  async executeConfirmation(confirmationId: string): Promise<ConfirmTicketResponse> {
    return this.confirmationRepository.manager.transaction(async (manager) => {
      const proof = await manager.findOne(TicketConfirmation, {
        where: { confirmationId },
        lock: { mode: 'pessimistic_write' },
      });
      if (!proof) throw new NotFoundException('Ticket confirmation not found');
      if (proof.ticketId) return this.toConfirmResponse(await manager.findOneOrFail(SupportTicket, { where: { id: proof.ticketId } }));
      if (proof.status !== TicketConfirmationStatus.PENDING) throw new ConflictException('Ticket confirmation is not pending');

      const payload = proof.payload as ReturnType<TicketsService['confirmationPayload']>;
      const mcpToolLogs = normalizeToolLogs({ logs: payload.mcp_tool_logs });
      const product = payload.product_model
        ? await manager.findOne(Product, { where: { modelCode: payload.product_model } })
        : null;
      const prefix = `TK-${this.getTodayDateStringVietnam()}-`;
      await manager.query('SELECT pg_advisory_xact_lock(hashtext($1))', [prefix]);
      const ticketCode = `${prefix}${String((await this.getLastSequence(prefix, manager)) + 1).padStart(3, '0')}`;
      const ticket = await manager.save(SupportTicket, manager.create(SupportTicket, {
        ticketCode,
        conversationId: proof.conversationId,
        userId: proof.userId,
        productId: product?.id ?? null,
        productModel: payload.product_model,
        errorCode: payload.error_code,
        subject: payload.subject,
        issueDescription: payload.description,
        mcpToolLogs,
        status: TicketStatus.OPEN,
        createdByAi: true,
      }));
      proof.ticketId = ticket.id;
      proof.status = TicketConfirmationStatus.COMPLETED;
      await manager.save(TicketConfirmation, proof);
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
  private async getLastSequence(prefix: string, manager: EntityManager): Promise<number> {
    const last = await manager.getRepository(SupportTicket)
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

  async createManual(user: JwtUser, dto: CreateTicketDto, idempotencyKey: string): Promise<PublicTicket> {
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
    if (existing) return toPublicTicket(checkExisting(existing));
    const ticket = this.ticketRepository.create({ticketCode: `TK-${randomUUID().replaceAll('-', '').slice(0, 24)}`, conversationId, userId:user.id, productId:product?.id ?? null, productModel, errorCode:dto.error_code?.trim() || null, subject:dto.subject, issueDescription:description, mcpToolLogs:[], createdByAi:false, manualIdempotencyKey:idempotencyKey, manualPayloadHash:hash, status:TicketStatus.OPEN});
    try { return toPublicTicket(await this.ticketRepository.save(ticket)); } catch (error) {
      if ((error as any)?.driverError?.code !== '23505' && (error as any)?.code !== '23505') throw error;
      const saved = await findExisting(); if (!saved) throw error; return toPublicTicket(checkExisting(saved));
    }
  }

  async detail(user: JwtUser, id: string): Promise<PublicTicket> {
    const ticket = await this.ticketRepository.findOne({where:{id}});
    if (!ticket || (user.role === UserRole.USER && ticket.userId !== user.id)) throw new NotFoundException('Ticket not found');
    return toPublicTicket(ticket);
  }

  async updateStatus(user: JwtUser, id: string, dto: UpdateTicketStatusDto): Promise<PublicTicket> {
    if (user.role !== UserRole.ADMIN) throw new ForbiddenException('Admin only');
    return this.ticketRepository.manager.transaction(async (manager) => {
      const ticket = await manager.findOne(SupportTicket, {where:{id}, lock:{mode:'pessimistic_write'}});
      if (!ticket) throw new NotFoundException('Ticket not found');
      const valid = (ticket.status === TicketStatus.OPEN && dto.status === TicketStatus.IN_PROGRESS) || (ticket.status === TicketStatus.IN_PROGRESS && dto.status === TicketStatus.CLOSED);
      if (!valid) throw new ConflictException('Invalid status transition');
      ticket.status = dto.status; return toPublicTicket(await manager.save(SupportTicket, ticket));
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
      order: { createdAt: 'DESC', id: 'DESC' },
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
