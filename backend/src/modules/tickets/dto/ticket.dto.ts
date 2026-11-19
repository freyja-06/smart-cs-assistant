import { IsEnum, IsInt, IsNotEmpty, IsOptional, IsString, IsUUID, MaxLength, MinLength, Min, Max } from 'class-validator';
import { Transform, Type } from 'class-transformer';
import { TicketStatus } from '../../../entities/index.js';
const trim = ({ value }: { value: unknown }) => typeof value === 'string' ? value.trim() : value;
export class CreateTicketDto { @Transform(trim) @IsString() @IsNotEmpty() @MaxLength(255) subject: string; @Transform(trim) @IsString() @MinLength(1) @MaxLength(5000) description: string; @IsOptional() @IsUUID() conversation_id?: string; @IsOptional() @Transform(trim) @IsString() @MaxLength(100) product_model?: string; @IsOptional() @Transform(trim) @IsString() @MaxLength(50) error_code?: string; @IsOptional() @Transform(trim) @IsString() @MaxLength(5000) steps_already_tried?: string; }
export class UpdateTicketStatusDto { @IsEnum(TicketStatus) status: TicketStatus; }
export class CreateTicketMessageDto { @Transform(trim) @IsString() @MinLength(1) @MaxLength(5000) content: string; }
export class ListMessagesDto { @IsOptional() @Type(() => Number) @IsInt() @Min(1) page?: number; @IsOptional() @Type(() => Number) @IsInt() @Min(1) @Max(100) limit?: number; }
export class CreateTicketDtoWithKey extends CreateTicketDto {}
