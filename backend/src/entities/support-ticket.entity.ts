import {
  Entity,
  PrimaryGeneratedColumn,
  Column,
  CreateDateColumn,
  UpdateDateColumn,
  ManyToOne,
  OneToMany,
  JoinColumn,
  Index,
  type Relation,
} from 'typeorm';
import { TicketStatus } from './enums.js';
import { ChatConversation } from './chat-conversation.entity.js';
import { User } from './user.entity.js';
import { Product } from './product.entity.js';
import { TicketMessage } from './ticket-message.entity.js';

@Entity('support_tickets')
@Index('UQ_support_tickets_owner_manual_key', ['userId', 'manualIdempotencyKey'], { unique: true })
export class SupportTicket {
  @PrimaryGeneratedColumn('uuid')
  id: string;

  @Column({ name: 'ticket_code', type: 'varchar', length: 32, unique: true })
  ticketCode: string;

  @Column({ name: 'conversation_id', type: 'uuid', nullable: true })
  conversationId: string | null;

  @ManyToOne(() => ChatConversation, { nullable: true, onDelete: 'SET NULL' })
  @JoinColumn({ name: 'conversation_id' })
  conversation: Relation<ChatConversation> | null;

  @Index()
  @Column({ name: 'user_id', type: 'uuid' })
  userId: string;

  @ManyToOne(() => User, { nullable: false, onDelete: 'CASCADE' })
  @JoinColumn({ name: 'user_id' })
  user: Relation<User>;

  @Index()
  @Column({ name: 'product_id', type: 'uuid', nullable: true })
  productId: string | null;

  @ManyToOne(() => Product, { nullable: true, onDelete: 'RESTRICT' })
  @JoinColumn({ name: 'product_id' })
  product: Relation<Product> | null;

  @Column({ name: 'product_model', type: 'varchar', length: 100, nullable: true })
  productModel: string | null;

  @Column({ name: 'error_code', type: 'varchar', nullable: true })
  errorCode: string | null;

  @Column({ name: 'subject', type: 'varchar', length: 255 })
  subject: string;

  @Column({ name: 'issue_description', type: 'text' })
  issueDescription: string;

  @Column({ name: 'mcp_tool_logs', type: 'jsonb', default: () => "'[]'::jsonb" })
  mcpToolLogs: Array<{ tool: string; status: string }>;

  @Column({
    type: 'enum',
    enum: TicketStatus,
    default: TicketStatus.OPEN,
  })
  status: TicketStatus;

  @Column({ name: 'manual_idempotency_key', type: 'varchar', nullable: true })
  manualIdempotencyKey: string | null;

  @Column({ name: 'manual_payload_hash', type: 'varchar', nullable: true })
  manualPayloadHash: string | null;

  @Column({ name: 'created_by_ai', type: 'boolean', default: false })
  createdByAi: boolean;

  @CreateDateColumn({ name: 'created_at' })
  createdAt: Date;

  @UpdateDateColumn({ name: 'updated_at' })
  updatedAt: Date;

  @OneToMany(() => TicketMessage, (m) => m.ticket)
  messages: Relation<TicketMessage[]>;
}
