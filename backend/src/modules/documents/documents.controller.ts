import {
  Controller,
  Get,
  Post,
  Delete,
  Body,
  Param,
  Query,
  HttpCode,
  HttpStatus,
  UseGuards,
  UseInterceptors,
  UploadedFile,
  BadRequestException,
  ParseUUIDPipe,
  Sse,
  MessageEvent,
} from '@nestjs/common';
import {
  ApiTags,
  ApiOperation,
  ApiResponse,
  ApiBearerAuth,
  ApiConsumes,
  ApiBody,
} from '@nestjs/swagger';
import { FileInterceptor } from '@nestjs/platform-express';
import { Observable } from 'rxjs';
import { DocumentsService } from './documents.service.js';
import { UploadDocumentDto } from './dto/upload-document.dto.js';
import {
  QueryDocumentDto,
  DocumentResponseDto,
  PaginatedDocumentsResponseDto,
  DocumentStatusDto,
} from './dto/document-response.dto.js';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { RolesGuard } from '../auth/roles.guard.js';
import { Roles } from '../auth/roles.decorator.js';
import { CurrentUser } from '../auth/current-user.decorator.js';
import type { JwtUser } from '../auth/auth.types.js';
import { UserRole, DocType } from '../../entities/enums.js';
import {
  documentFileFilter,
  documentStorage,
  FileCleanupInterceptor,
} from './documents.multer.js';

@ApiTags('documents')
@ApiBearerAuth()
@UseGuards(JwtAuthGuard, RolesGuard)
@Roles(UserRole.ADMIN)
@ApiResponse({ status: 401, description: 'Unauthorized' })
@ApiResponse({ status: 403, description: 'Forbidden - requires admin role' })
@Controller('documents')
export class DocumentsController {
  constructor(private readonly documentsService: DocumentsService) {}

  @Post('upload')
  @HttpCode(HttpStatus.ACCEPTED)
  @UseInterceptors(
    FileInterceptor('file', {
      storage: documentStorage,
      fileFilter: documentFileFilter,
      limits: {
        fileSize: 50 * 1024 * 1024, // 50MB
      },
    }),
    FileCleanupInterceptor,
  )
  @ApiOperation({ summary: 'Upload a knowledge document (admin only)' })
  @ApiConsumes('multipart/form-data')
  @ApiBody({
    schema: {
      type: 'object',
      required: ['file', 'docType'],
      properties: {
        file: {
          type: 'string',
          format: 'binary',
          description: 'Document file (.pdf or .docx, max 50MB)',
        },
        docType: {
          type: 'string',
          enum: Object.values(DocType),
          description: 'Document type',
        },
        productId: {
          type: 'string',
          format: 'uuid',
          description: 'Optional associated product ID',
        },
      },
    },
  })
  @ApiResponse({
    status: 202,
    description: 'Document uploaded and queued for processing',
    type: DocumentResponseDto,
  })
  @ApiResponse({
    status: 400,
    description: 'Invalid file, missing file, or product not found',
  })
  @ApiResponse({
    status: 413,
    description: 'Payload too large (max 50MB)',
  })
  upload(
    @UploadedFile() file: Express.Multer.File | undefined,
    @Body() uploadDocumentDto: UploadDocumentDto,
    @CurrentUser() user: JwtUser,
  ): Promise<DocumentResponseDto> {
    if (!file) {
      throw new BadRequestException('File is required');
    }
    return this.documentsService.upload(file, uploadDocumentDto, user);
  }

  @Get()
  @ApiOperation({
    summary: 'Get all knowledge documents with optional filters (admin only)',
  })
  @ApiResponse({
    status: 200,
    description: 'Return documents',
    type: PaginatedDocumentsResponseDto,
  })
  @ApiResponse({ status: 400, description: 'Invalid query parameters' })
  findAll(
    @Query() query: QueryDocumentDto,
  ): Promise<{ data: DocumentResponseDto[]; total: number }> {
    return this.documentsService.findAll(query);
  }

  @Get(':id/status')
  @ApiOperation({ summary: 'Get document processing status (admin only)' })
  @ApiResponse({
    status: 200,
    description: 'Return document processing status',
    type: DocumentStatusDto,
  })
  @ApiResponse({ status: 400, description: 'Invalid UUID format' })
  @ApiResponse({ status: 404, description: 'Document not found' })
  getStatus(
    @Param('id', ParseUUIDPipe) id: string,
  ): Promise<DocumentStatusDto> {
    return this.documentsService.getStatus(id);
  }

  @Sse(':id/progress-stream')
  @ApiOperation({
    summary: 'Stream real-time document ingestion progress via SSE (admin only)',
  })
  @ApiResponse({
    status: 200,
    description: 'SSE stream emitting started, progress, completed, error events',
  })
  streamProgress(
    @Param('id', ParseUUIDPipe) id: string,
  ): Observable<MessageEvent> {
    return this.documentsService.streamDocumentProgress(id);
  }

  // TODO(backlog): GET /documents/:id/download — view/download the original file (needed for page citations).

  @Delete(':id')
  @HttpCode(HttpStatus.NO_CONTENT)
  @ApiOperation({ summary: 'Delete a knowledge document (admin only)' })
  @ApiResponse({
    status: 204,
    description: 'Document deleted successfully',
  })
  @ApiResponse({ status: 400, description: 'Invalid UUID format' })
  @ApiResponse({ status: 404, description: 'Document not found' })
  @ApiResponse({
    status: 409,
    description: 'Document is still being processed',
  })
  remove(@Param('id', ParseUUIDPipe) id: string): Promise<void> {
    return this.documentsService.remove(id);
  }
}
