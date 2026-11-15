import {
  Body,
  Controller,
  Get,
  HttpCode,
  HttpStatus,
  Post,
  Query,
  UseGuards,
} from '@nestjs/common';
import {
  ApiBearerAuth,
  ApiOperation,
  ApiResponse,
  ApiTags,
} from '@nestjs/swagger';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { RolesGuard } from '../auth/roles.guard.js';
import { Roles } from '../auth/roles.decorator.js';
import { CurrentUser } from '../auth/current-user.decorator.js';
import type { JwtUser } from '../auth/auth.types.js';
import { UserRole } from '../../entities/enums.js';
import { TicketsService } from './tickets.service.js';
import { ConfirmTicketDto, ListTicketsDto } from './dto/index.js';

@ApiTags('tickets')
@ApiBearerAuth()
@UseGuards(JwtAuthGuard, RolesGuard)
@Controller('tickets')
export class TicketsController {
  constructor(private readonly ticketsService: TicketsService) {}

  @Post('confirm')
  @Roles(UserRole.USER)
  @HttpCode(HttpStatus.CREATED)
  @ApiOperation({
    summary: 'Khách hàng xác nhận gửi phiếu hỗ trợ (Ticket Confirmation)',
    description:
      'Tạo bản ghi support_tickets với trạng thái ban đầu open sau khi AI gợi ý tạo ticket.',
  })
  @ApiResponse({
    status: 201,
    description: 'Tạo phiếu hỗ trợ thành công',
  })
  @ApiResponse({
    status: 400,
    description: 'Validation error (thiếu subject/description, UUID sai định dạng)',
  })
  @ApiResponse({
    status: 403,
    description: 'Forbidden - Chỉ dành riêng cho user hoặc không sở hữu conversation',
  })
  @ApiResponse({
    status: 404,
    description: 'Conversation không tồn tại',
  })
  async confirm(
    @CurrentUser() user: JwtUser,
    @Body() dto: ConfirmTicketDto,
  ) {
    return this.ticketsService.confirm(user, dto);
  }

  @Get()
  @Roles(UserRole.USER, UserRole.ADMIN)
  @ApiOperation({
    summary: 'Lấy danh sách phiếu hỗ trợ',
    description:
      'User chỉ xem danh sách phiếu do mình tạo; Admin xem toàn bộ phiếu trong hệ thống.',
  })
  @ApiResponse({
    status: 200,
    description: 'Danh sách phiếu hỗ trợ kèm tổng số lượng',
  })
  @ApiResponse({
    status: 400,
    description: 'Validation error (status không hợp lệ, limit/page không hợp lệ)',
  })
  async list(
    @CurrentUser() user: JwtUser,
    @Query() query: ListTicketsDto,
  ) {
    return this.ticketsService.list(user, query);
  }
}
