import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { Transform } from 'class-transformer';
import {
  IsArray,
  IsNotEmpty,
  IsOptional,
  IsString,
  IsUUID,
  MaxLength,
  MinLength,
} from 'class-validator';

export class ConfirmTicketDto {
  @ApiProperty({
    description: 'ID cuộc hội thoại chat liên quan đến ticket',
    example: 'f5d9472e-0a56-4b92-8051-54e7d97bfa92',
  })
  @IsUUID(undefined, { message: 'conversation_id phải là định dạng UUID' })
  @IsNotEmpty({ message: 'conversation_id không được để trống' })
  conversation_id: string;

  @ApiPropertyOptional({
    description: 'Model sản phẩm do khách hàng xác nhận',
    example: 'T2310VBTN',
    maxLength: 100,
  })
  @IsOptional()
  @Transform(({ value }) =>
    typeof value === 'string' ? value.trim() || null : value,
  )
  @IsString({ message: 'product_model phải là chuỗi ký tự' })
  @MaxLength(100, { message: 'product_model tối đa 100 ký tự' })
  product_model?: string | null;

  @ApiPropertyOptional({
    description: 'Mã lỗi sản phẩm (nếu có)',
    example: 'OE',
    maxLength: 50,
  })
  @IsOptional()
  @Transform(({ value }) =>
    typeof value === 'string' ? value.trim() || null : value,
  )
  @IsString({ message: 'error_code phải là chuỗi ký tự' })
  @MaxLength(50, { message: 'error_code tối đa 50 ký tự' })
  error_code?: string | null;

  @ApiProperty({
    description: 'Tiêu đề phiếu hỗ trợ',
    example: 'Máy giặt LG T2310VBTN lỗi OE không thoát nước',
    minLength: 1,
    maxLength: 255,
  })
  @Transform(({ value }) =>
    typeof value === 'string' ? value.trim() : value,
  )
  @IsString({ message: 'subject phải là chuỗi ký tự' })
  @IsNotEmpty({ message: 'subject không được để trống' })
  @MinLength(1, { message: 'subject tối thiểu 1 ký tự' })
  @MaxLength(255, { message: 'subject tối đa 255 ký tự' })
  subject: string;

  @ApiProperty({
    description: 'Mô tả chi tiết sự cố',
    example:
      'Đã làm theo hướng dẫn tháo vệ sinh lưới lọc nhưng máy vẫn báo lỗi OE khi đến chu trình xả.',
    minLength: 1,
    maxLength: 5000,
  })
  @Transform(({ value }) =>
    typeof value === 'string' ? value.trim() : value,
  )
  @IsString({ message: 'description phải là chuỗi ký tự' })
  @IsNotEmpty({ message: 'description không được để trống' })
  @MinLength(1, { message: 'description tối thiểu 1 ký tự' })
  @MaxLength(5000, { message: 'description tối đa 5000 ký tự' })
  description: string;

  @ApiPropertyOptional({
    description: 'Lịch sử log các tool MCP đã gọi',
    example: ['lookup_error_code: OE -> Đã gợi ý kiểm tra van và lưới lọc'],
    type: [String],
    default: [],
  })
  @IsOptional()
  @IsArray({ message: 'mcp_tool_logs phải là một mảng' })
  @IsString({
    each: true,
    message: 'mỗi phần tử trong mcp_tool_logs phải là chuỗi',
  })
  mcp_tool_logs?: string[] = [];
}
