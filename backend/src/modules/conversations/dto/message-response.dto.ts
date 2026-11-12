import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { ChatSender } from '../../../entities/enums.js';

export class MessageResponseDto {
  @ApiProperty({ example: '7d9b23f1-4321-4def-a1b2-c3d4e5f6a7b8' })
  id: string;

  @ApiProperty({ example: 'f5d9472e-0a56-4b92-8051-54e7d97bfa92' })
  conversationId: string;

  @ApiProperty({ enum: ChatSender, example: ChatSender.USER })
  sender: ChatSender;

  @ApiProperty({
    example:
      'Máy giặt LG T2310VBTN của tôi báo lỗi OE và không chịu xả nước, phải làm sao?',
  })
  content: string;

  @ApiProperty({
    example: [],
    description: 'Array of citation references',
  })
  citations: Record<string, unknown>[];

  @ApiPropertyOptional({
    example:
      'Vui lòng ngắt nguồn điện và khóa van cấp nước trước khi thao tác.',
    nullable: true,
  })
  safetyWarning: string | null;

  @ApiPropertyOptional({
    example: null,
    nullable: true,
    description: 'Suggested action for user or frontend confirmation',
  })
  suggestedAction: Record<string, unknown> | null;

  @ApiProperty({ example: '2026-11-11T08:00:10.000Z' })
  createdAt: Date;
}
