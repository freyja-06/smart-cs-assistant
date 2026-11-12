import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { ConversationStatus } from '../../../entities/enums.js';

export class ConversationResponseDto {
  @ApiProperty({ example: 'f5d9472e-0a56-4b92-8051-54e7d97bfa92' })
  id: string;

  @ApiProperty({ example: 'c1a2b3c4-d5e6-7f8a-9b0c-1d2e3f4a5b6c' })
  userId: string;

  @ApiProperty({ example: 'Cuộc trò chuyện mới' })
  title: string;

  @ApiProperty({ enum: ConversationStatus, example: ConversationStatus.ACTIVE })
  status: ConversationStatus;

  @ApiPropertyOptional({
    example: 'a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11',
    nullable: true,
  })
  productId: string | null;

  @ApiProperty({ example: '2026-11-11T08:00:00.000Z' })
  createdAt: Date;

  @ApiProperty({ example: '2026-11-11T08:15:00.000Z' })
  updatedAt: Date;
}
