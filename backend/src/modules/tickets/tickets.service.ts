import { Injectable, Logger } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { FindOptionsWhere, Repository } from 'typeorm';
import { Product, SupportTicket, TicketStatus, UserRole } from '../../entities/index.js';
import type { JwtUser } from '../auth/auth.types.js';
import { ConversationsService } from '../conversations/conversations.service.js';
import { ConfirmTicketDto, ListTicketsDto } from './dto/index.js';
import { uniqueViolationColumn } from '../../common/db-errors.js';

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

  async confirm(
    user: JwtUser,
    dto: ConfirmTicketDto,
  ): Promise<ConfirmTicketResponse> {
    // 1. Verify conversation ownership (throws 404 if not found, 403 if not owned)
    await this.conversationsService.checkOwnership(dto.conversation_id, user.id);

    // 2. Resolve product if modelCode matches exactly
    const productModel = dto.product_model?.trim() || null;
    const errorCode = dto.error_code?.trim() || null;
    let productId: string | null = null;

    if (productModel) {
      const product = await this.productRepository.findOne({
        where: { modelCode: productModel },
      });
      if (product) {
        productId = product.id;
      }
    }

    const dateStr = this.getTodayDateStringVietnam();
    const prefix = `TK-${dateStr}-`;

    const MAX_RETRIES = 3;
    let lastError: unknown;

    for (let attempt = 0; attempt < MAX_RETRIES; attempt++) {
      try {
        const seq = String((await this.getLastSequence(prefix)) + 1).padStart(
          3,
          '0',
        );
        const ticketCode = `${prefix}${seq}`;

        const ticket = this.ticketRepository.create({
          ticketCode,
          conversationId: dto.conversation_id,
          userId: user.id,
          productId,
          productModel,
          errorCode,
          subject: dto.subject,
          issueDescription: dto.description,
          mcpToolLogs: dto.mcp_tool_logs ?? [],
          status: TicketStatus.OPEN,
          createdByAi: true,
        });

        const saved = await this.ticketRepository.save(ticket);
        return {
          id: saved.id,
          ticketCode: saved.ticketCode,
          status: saved.status,
          subject: saved.subject,
          createdAt: saved.createdAt,
        };
      } catch (err) {
        lastError = err;
        const isUnique =
          uniqueViolationColumn(err, this.ticketRepository.metadata) ===
            'ticketCode' ||
          (err as any)?.driverError?.code === '23505' ||
          (err as any)?.code === '23505';

        if (isUnique && attempt < MAX_RETRIES - 1) {
          this.logger.warn(
            `Unique violation on ticketCode, retrying insert (attempt ${attempt + 1}/${MAX_RETRIES})`,
          );
          continue;
        }
        throw err;
      }
    }

    throw lastError;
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
