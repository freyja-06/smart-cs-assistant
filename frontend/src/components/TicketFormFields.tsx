import { composeTicketDescription, ticketLimits, trimTicketFields, type TicketFields } from '../lib/ticketFields';

type Props = { fields: TicketFields; onChange: (fields: TicketFields) => void; disabled: boolean };

export default function TicketFormFields({ fields, onChange, disabled }: Props) {
  const update = (name: keyof TicketFields, value: string) => onChange({ ...fields, [name]: value });
  const normalized = trimTicketFields(fields);
  return <>
    <fieldset className="ticket-fields" disabled={disabled}>
      <label>Model thiết bị (tùy chọn)<input placeholder="Ví dụ: LG T2310VBTN" name="product_model" value={fields.product_model ?? ''} maxLength={ticketLimits.model} onChange={event => update('product_model', event.target.value)} /></label>
      <label>Mã lỗi (tùy chọn)<input placeholder="Ví dụ: E10" name="error_code" value={fields.error_code ?? ''} maxLength={ticketLimits.code} onChange={event => update('error_code', event.target.value)} /></label>
      <label className="ticket-field-wide">Tiêu đề<input placeholder="Tóm tắt vấn đề cần hỗ trợ" name="subject" required value={fields.subject} maxLength={ticketLimits.subject} onChange={event => update('subject', event.target.value)} /></label>
      <label className="ticket-field-wide">Mô tả vấn đề<textarea placeholder="Mô tả hiện tượng, thời điểm xảy ra và thông tin liên quan…" name="description" required rows={4} value={fields.description} maxLength={ticketLimits.description} onChange={event => update('description', event.target.value)} /></label>
      <label className="ticket-field-wide">Các bước đã thử (tùy chọn)<textarea placeholder="Những thao tác bạn đã thực hiện để kiểm tra" name="steps_already_tried" rows={2} value={fields.steps_already_tried ?? ''} maxLength={ticketLimits.description} onChange={event => update('steps_already_tried', event.target.value)} /></label>
    </fieldset>
    {normalized.steps_already_tried && <details className="ticket-description-preview" open>
      <summary>Xem trước nội dung gửi</summary><p className="ticket-text">{composeTicketDescription(normalized)}</p>
    </details>}
  </>;
}
