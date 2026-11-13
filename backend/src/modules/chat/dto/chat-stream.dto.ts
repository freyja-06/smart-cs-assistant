import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { Transform } from 'class-transformer';
import {
  IsNotEmpty,
  IsOptional,
  IsString,
  IsUUID,
  Length,
} from 'class-validator';

export class ChatStreamDto {
  @ApiPropertyOptional({
    example: 'f5d9472e-0a56-4b92-8051-54e7d97bfa92',
    description:
      'UUID của phiên hội thoại (nếu không truyền hoặc null/rỗng sẽ tự tạo mới)',
  })
  @Transform(({ value }) => {
    if (value === null || value === undefined) return undefined;
    if (typeof value === 'string' && value.trim() === '') return undefined;
    return value;
  })
  @IsOptional()
  @IsUUID(undefined, { message: 'conversation_id must be a valid UUID' })
  conversation_id?: string;

  @ApiProperty({
    example:
      'Tôi đã làm sạch lưới lọc cặn rồi nhưng máy vẫn tiếp tục kêu tít tít và báo lỗi OE',
    description: 'Nội dung tin nhắn người dùng',
    minLength: 1,
    maxLength: 4000,
  })
  @Transform(({ value }) => (typeof value === 'string' ? value.trim() : value))
  @IsString({ message: 'message must be a string' })
  @IsNotEmpty({ message: 'message must not be empty' })
  @Length(1, 4000, { message: 'message must be between 1 and 4000 characters' })
  message: string;
}
