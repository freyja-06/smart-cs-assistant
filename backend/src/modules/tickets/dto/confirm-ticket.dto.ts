import { IsNotEmpty, IsOptional, IsString, IsUUID, MaxLength, MinLength } from 'class-validator';
import { Transform } from 'class-transformer';
const trim = ({ value }: { value: unknown }) => typeof value === 'string' ? value.trim() : value;
export class ConfirmTicketDto {
 @IsUUID() proposal_id: string;
 @Transform(trim) @IsString() @IsNotEmpty() @MaxLength(255) subject: string;
 @Transform(trim) @IsString() @MinLength(1) @MaxLength(5000) description: string;
 @IsOptional() @Transform(trim) @IsString() @MaxLength(100) product_model?: string;
 @IsOptional() @Transform(trim) @IsString() @MaxLength(50) error_code?: string;
 @IsOptional() @Transform(trim) @IsString() @MaxLength(5000) steps_already_tried?: string;
 conversation_id: string;
 mcp_tool_logs?: never;
}
