import { Column, CreateDateColumn, Entity, PrimaryGeneratedColumn, Unique, UpdateDateColumn } from 'typeorm';

export enum TicketConfirmationStatus {
  PENDING = 'pending',
  COMPLETED = 'completed',
}

@Entity('ticket_confirmations')
@Unique('uq_ticket_confirmations_proposal_id', ['proposalId'])
export class TicketConfirmation {
  @PrimaryGeneratedColumn('uuid', { name: 'confirmation_id' })
  confirmationId: string;

  @Column({ name: 'proposal_id', type: 'uuid' })
  proposalId: string;

  @Column({ name: 'user_id', type: 'uuid' })
  userId: string;

  @Column({ name: 'conversation_id', type: 'uuid', nullable: true })
  conversationId: string | null;

  @Column({ type: 'jsonb' })
  payload: Record<string, unknown>;

  @Column({ name: 'payload_hash', length: 64 })
  payloadHash: string;

  @Column({ type: 'enum', enum: TicketConfirmationStatus, default: TicketConfirmationStatus.PENDING })
  status: TicketConfirmationStatus;

  @Column({ name: 'ticket_id', type: 'uuid', nullable: true })
  ticketId: string | null;

  @CreateDateColumn({ name: 'created_at' })
  createdAt: Date;

  @UpdateDateColumn({ name: 'updated_at' })
  updatedAt: Date;
}
