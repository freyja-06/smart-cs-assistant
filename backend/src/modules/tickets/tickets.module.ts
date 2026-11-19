import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { ChatMessage, Product, SupportTicket, TicketConfirmation, TicketMessage } from '../../entities/index.js';
import { AuthModule } from '../auth/auth.module.js';
import { ConversationsModule } from '../conversations/conversations.module.js';
import { TicketsController } from './tickets.controller.js';
import { TicketsService } from './tickets.service.js';
import { InternalTicketsController } from './internal-tickets.controller.js';
import { TicketDispatch } from './ticket-dispatch.js';

@Module({
  imports: [
    TypeOrmModule.forFeature([SupportTicket, Product, TicketMessage, ChatMessage, TicketConfirmation]),
    ConversationsModule,
    AuthModule,
  ],
  controllers: [TicketsController, InternalTicketsController],
  providers: [TicketsService, TicketDispatch],
  exports: [TicketsService],
})
export class TicketsModule {}
