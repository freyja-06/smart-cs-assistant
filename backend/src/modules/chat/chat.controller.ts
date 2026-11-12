import {
  Body,
  Controller,
  HttpStatus,
  Logger,
  Post,
  Res,
  UseGuards,
} from '@nestjs/common';
import {
  ApiBearerAuth,
  ApiOperation,
  ApiResponse,
  ApiTags,
} from '@nestjs/swagger';
import type { Response } from 'express';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import type { ReadableStream as WebReadableStream } from 'node:stream/web';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { CurrentUser } from '../auth/current-user.decorator.js';
import type { JwtUser } from '../auth/auth.types.js';
import { ChatService } from './chat.service.js';
import { ChatStreamDto } from './dto/index.js';

@ApiTags('chat')
@ApiBearerAuth()
@UseGuards(JwtAuthGuard)
@Controller('chat')
export class ChatController {
  private readonly logger = new Logger(ChatController.name);

  constructor(private readonly chatService: ChatService) {}

  @Post('stream')
  @ApiOperation({
    summary: 'SSE Chat đa hội thoại streaming với AI Agent',
    description: 'Xử lý tin nhắn và stream phản hồi qua Server-Sent Events',
  })
  @ApiResponse({
    status: 200,
    description: 'SSE stream (text/event-stream)',
  })
  @ApiResponse({
    status: 400,
    description:
      'Validation error (message rỗng, quá dài, conversation_id không hợp lệ)',
  })
  @ApiResponse({
    status: 403,
    description: 'Không có quyền truy cập conversation của người khác',
  })
  @ApiResponse({
    status: 404,
    description: 'Conversation không tồn tại',
  })
  async stream(
    @CurrentUser() user: JwtUser,
    @Body() dto: ChatStreamDto,
    @Res() res: Response,
  ): Promise<void> {
    // 1. Conversation ownership / creation (BEFORE headers sent)
    // If checkOwnership throws 404/403, headers are not flushed and Nest returns standard JSON error
    const { conversation, isNew } =
      await this.chatService.getOrCreateConversation(user, dto);

    // 2. Open the stream - only now
    res.status(HttpStatus.OK);
    res.setHeader('Content-Type', 'text/event-stream; charset=utf-8');
    res.setHeader('Cache-Control', 'no-cache, no-transform');
    res.setHeader('Connection', 'keep-alive');
    res.setHeader('X-Accel-Buffering', 'no');
    if (typeof res.flushHeaders === 'function') {
      res.flushHeaders();
    }

    if (isNew) {
      const metaPayload = JSON.stringify({
        conversation_id: conversation.id,
        title: conversation.title,
      });
      res.write(`event: conversation_meta\ndata: ${metaPayload}\n\n`);
    }

    const abortController = new AbortController();
    const onClose = () => {
      if (!res.writableFinished) {
        abortController.abort();
      }
    };
    res.on('close', onClose);

    try {
      // 3 & 4. Save user message and retrieve up to 9 history messages
      const history = await this.chatService.saveUserMessageAndGetHistory(
        conversation.id,
        dto.message,
      );

      if (abortController.signal.aborted) {
        return;
      }

      // 5. Call AI service
      let aiResponse: globalThis.Response;
      try {
        aiResponse = await this.chatService.callAiStream(
          conversation.id,
          history,
          dto.message,
          abortController.signal,
        );
      } catch (fetchErr) {
        if (abortController.signal.aborted) {
          return;
        }
        this.logger.error(`AI service fetch failed: ${fetchErr}`);
        res.write(
          'event: error\ndata: {"message":"Dịch vụ AI đang quá tải, vui lòng thử lại sau giây lát."}\n\n',
        );
        res.end();
        return;
      }

      if (!aiResponse.ok) {
        this.logger.error(
          `AI service returned status ${aiResponse.status} ${aiResponse.statusText}`,
        );
        res.write(
          'event: error\ndata: {"message":"Dịch vụ AI đang quá tải, vui lòng thử lại sau giây lát."}\n\n',
        );
        res.end();
        return;
      }

      if (!aiResponse.body) {
        res.end();
        return;
      }

      // TODO(T3.4): Temporary passthrough until SSE frame parser and persistence are added in T3.4
      try {
        const nodeStream = Readable.fromWeb(
          aiResponse.body as WebReadableStream,
        );
        await pipeline(nodeStream, res, { end: false });
      } catch (pipeErr) {
        if (!abortController.signal.aborted) {
          this.logger.error(`Pipeline stream error: ${pipeErr}`);
        }
      } finally {
        if (!res.writableEnded) {
          res.end();
        }
      }
    } catch (err) {
      if (abortController.signal.aborted) {
        return;
      }
      this.logger.error(`Chat stream processing error: ${err}`);
      if (!res.writableEnded) {
        res.write(
          'event: error\ndata: {"message":"Đã có lỗi xảy ra, vui lòng thử lại sau."}\n\n',
        );
        res.end();
      }
    } finally {
      if (typeof res.off === 'function') {
        res.off('close', onClose);
      } else if (typeof res.removeListener === 'function') {
        res.removeListener('close', onClose);
      }
    }
  }
}
