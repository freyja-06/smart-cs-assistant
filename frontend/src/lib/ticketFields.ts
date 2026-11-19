import type { CreateTicketInput } from '../types/ticket';

export const ticketLimits = { subject: 255, description: 5000, model: 100, code: 50, message: 5000 } as const;
export type TicketFields = Omit<CreateTicketInput, 'conversation_id'>;

export function trimTicketFields(fields: TicketFields): TicketFields {
  const product_model = fields.product_model?.trim();
  const error_code = fields.error_code?.trim();
  const steps_already_tried = fields.steps_already_tried?.trim();
  return {
    subject: fields.subject.trim(), description: fields.description.trim(),
    ...(product_model ? { product_model } : {}), ...(error_code ? { error_code } : {}),
    ...(steps_already_tried ? { steps_already_tried } : {}),
  };
}

export function composeTicketDescription({ description, steps_already_tried }: TicketFields): string {
  return steps_already_tried ? description + '\n\nCác bước đã thử:\n' + steps_already_tried : description;
}

export function ticketFieldError(fields: TicketFields): string | null {
  if (!fields.subject || !fields.description) return 'Vui lòng điền tiêu đề và mô tả vấn đề.';
  if (fields.subject.length > ticketLimits.subject) return 'Tiêu đề tối đa 255 ký tự.';
  if (composeTicketDescription(fields).length > ticketLimits.description) return 'Mô tả và các bước đã thử (gồm cả tiêu đề mục) tối đa 5000 ký tự.';
  if ((fields.product_model?.length ?? 0) > ticketLimits.model) return 'Model thiết bị tối đa 100 ký tự.';
  if ((fields.error_code?.length ?? 0) > ticketLimits.code) return 'Mã lỗi tối đa 50 ký tự.';
  return null;
}

export function isProposalId(value: unknown): value is string {
  return typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value);
}
