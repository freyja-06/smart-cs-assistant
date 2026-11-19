import {
  Entity,
  PrimaryGeneratedColumn,
  Column,
  CreateDateColumn,
  ManyToOne,
  JoinColumn,
  Index,
  type Relation,
} from 'typeorm';
import { ChatSender } from './enums.js';
import { ChatConversation } from './chat-conversation.entity.js';

@Entity('chat_messages')
export class ChatMessage {
  @PrimaryGeneratedColumn('uuid')
  id: string;

  @Index()
  @Column({ name: 'conversation_id', type: 'uuid' })
  conversationId: string;

  @ManyToOne(() => ChatConversation, (c) => c.messages, {
    nullable: false,
    onDelete: 'CASCADE',
  })
  @JoinColumn({ name: 'conversation_id' })
  conversation: Relation<ChatConversation>;

  @Column({
    type: 'enum',
    enum: ChatSender,
  })
  sender: ChatSender;

  @Column({ type: 'text' })
  content: string;

  @Column({ type: 'jsonb', default: () => "'[]'::jsonb" })
  citations: Record<string, unknown>[];

  @Column({ name: 'safety_warning', type: 'text', nullable: true })
  safetyWarning: string | null;

  @Column({ name: 'suggested_action', type: 'jsonb', nullable: true })
  suggestedAction: Record<string, unknown> | null;

  @Column({ name: 'mcp_tool_logs', type: 'jsonb', default: () => "'[]'::jsonb" })
  mcpToolLogs: Array<{ tool: string; status: string }>;

  @CreateDateColumn({ name: 'created_at' })
  createdAt: Date;
}
