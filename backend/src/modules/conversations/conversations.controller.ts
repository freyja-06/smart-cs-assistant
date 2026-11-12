import {
  Body,
  Controller,
  Delete,
  Get,
  HttpCode,
  HttpStatus,
  Param,
  ParseUUIDPipe,
  Patch,
  Post,
  UseGuards,
} from '@nestjs/common';
import {
  ApiBearerAuth,
  ApiOperation,
  ApiResponse,
  ApiTags,
} from '@nestjs/swagger';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { CurrentUser } from '../auth/current-user.decorator.js';
import type { JwtUser } from '../auth/auth.types.js';
import { ConversationsService } from './conversations.service.js';
import {
  CreateConversationDto,
  UpdateConversationDto,
  ConversationResponseDto,
  MessageResponseDto,
} from './dto/index.js';

@ApiTags('conversations')
@ApiBearerAuth()
@UseGuards(JwtAuthGuard)
@ApiResponse({ status: 401, description: 'Unauthorized' })
@Controller('conversations')
export class ConversationsController {
  constructor(private readonly conversationsService: ConversationsService) {}

  @Get()
  @ApiOperation({ summary: 'Get all conversations of current user' })
  @ApiResponse({
    status: 200,
    description: 'Return all conversations of current user',
    type: [ConversationResponseDto],
  })
  findAll(@CurrentUser() user: JwtUser): Promise<ConversationResponseDto[]> {
    return this.conversationsService.findAll(user.id);
  }

  @Post()
  @ApiOperation({ summary: 'Create a new conversation' })
  @ApiResponse({
    status: 201,
    description: 'Conversation created successfully',
    type: ConversationResponseDto,
  })
  @ApiResponse({
    status: 400,
    description: 'Bad request - invalid input or product not found',
  })
  create(
    @CurrentUser() user: JwtUser,
    @Body() createDto: CreateConversationDto,
  ): Promise<ConversationResponseDto> {
    return this.conversationsService.create(user.id, createDto);
  }

  @Get(':id/messages')
  @ApiOperation({ summary: 'Get all messages of a conversation' })
  @ApiResponse({
    status: 200,
    description: 'Return messages of conversation',
    type: [MessageResponseDto],
  })
  @ApiResponse({ status: 400, description: 'Invalid UUID format' })
  @ApiResponse({
    status: 403,
    description: 'You do not have access to this conversation',
  })
  @ApiResponse({ status: 404, description: 'Conversation not found' })
  getMessages(
    @Param('id', ParseUUIDPipe) id: string,
    @CurrentUser() user: JwtUser,
  ): Promise<MessageResponseDto[]> {
    return this.conversationsService.getMessages(id, user.id);
  }

  @Patch(':id')
  @ApiOperation({ summary: 'Update conversation title' })
  @ApiResponse({
    status: 200,
    description: 'Conversation updated successfully',
    type: ConversationResponseDto,
  })
  @ApiResponse({
    status: 400,
    description: 'Invalid UUID format or invalid body',
  })
  @ApiResponse({
    status: 403,
    description: 'You do not have access to this conversation',
  })
  @ApiResponse({ status: 404, description: 'Conversation not found' })
  update(
    @Param('id', ParseUUIDPipe) id: string,
    @CurrentUser() user: JwtUser,
    @Body() updateDto: UpdateConversationDto,
  ): Promise<ConversationResponseDto> {
    return this.conversationsService.update(id, user.id, updateDto);
  }

  @Delete(':id')
  @HttpCode(HttpStatus.NO_CONTENT)
  @ApiOperation({ summary: 'Delete conversation' })
  @ApiResponse({
    status: 204,
    description: 'Conversation deleted successfully',
  })
  @ApiResponse({ status: 400, description: 'Invalid UUID format' })
  @ApiResponse({
    status: 403,
    description: 'You do not have access to this conversation',
  })
  @ApiResponse({ status: 404, description: 'Conversation not found' })
  remove(
    @Param('id', ParseUUIDPipe) id: string,
    @CurrentUser() user: JwtUser,
  ): Promise<void> {
    return this.conversationsService.remove(id, user.id);
  }
}
