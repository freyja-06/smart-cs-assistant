import { Body, Controller, Headers, HttpCode, Post } from '@nestjs/common';
import { ApiExcludeController } from '@nestjs/swagger';
import { IsUUID } from 'class-validator';
import { TicketDispatch } from './ticket-dispatch.js';
import { TicketsService } from './tickets.service.js';

class ExecuteTicketDto {
  @IsUUID()
  confirmation_id: string;
}

@ApiExcludeController()
@Controller('internal/tickets')
export class InternalTicketsController {
  constructor(
    private readonly dispatch: TicketDispatch,
    private readonly tickets: TicketsService,
  ) {}

  @Post('execute')
  @HttpCode(200)
  async execute(@Headers('authorization') authorization: string | undefined, @Body() dto: ExecuteTicketDto) {
    this.dispatch.authorizeCallback(authorization);
    return this.tickets.executeConfirmation(dto.confirmation_id);
  }
}
