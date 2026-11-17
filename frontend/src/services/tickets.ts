import axios from 'axios';
import { api } from '../lib/api';
import type { ConfirmTicketInput, SupportTicket, TicketList } from '../types/ticket';
function ticket(value: unknown): SupportTicket {
  if (!value || typeof value !== 'object') throw new Error('Phản hồi Ticket chưa đúng contract đã mô tả.');
  const row = value as Partial<SupportTicket>;
  if (typeof row.id !== 'string' || !row.id || typeof row.subject !== 'string' || typeof row.status !== 'string' || typeof row.createdAt !== 'string')
    throw new Error('Phản hồi Ticket thiếu thông tin. Cần đối chiếu DTO với backend.');
  if (row.ticketCode !== undefined && typeof row.ticketCode !== 'string') throw new Error('Mã Ticket không hợp lệ.');
  return row as SupportTicket;
}
export const ticketsApi = {
  confirm: async (input: ConfirmTicketInput): Promise<SupportTicket> => {
    // Send only the ticket confirmation fields.
    const { conversation_id, product_model, error_code, subject, description, mcp_tool_logs } = input;
    return ticket((await api.post('/tickets/confirm', { conversation_id, product_model, error_code, subject, description, mcp_tool_logs })).data);
  },
  getAll: async (signal?: AbortSignal): Promise<TicketList> => {
    const { data } = await api.get('/tickets', { signal });
    if (!data || !Array.isArray(data.data) || typeof data.total !== 'number') throw new Error('Danh sách Ticket chưa đúng contract. Cần đối chiếu DTO với backend.');
    return { data: data.data.map(ticket), total: data.total };
  },
};
export function ticketError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 404) return 'API phiếu hỗ trợ chưa khả dụng hoặc cuộc trò chuyện không còn tồn tại.';
    if (error.response?.status === 403) return 'Tài khoản này không được phép tạo phiếu hỗ trợ.';
    if (error.response?.status === 401) return 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.';
    if (error.response?.status === 400) return 'Thông tin chưa hợp lệ. Kiểm tra model, nội dung và các trường bắt buộc.';
    if (error.response?.status === 409) return 'Yêu cầu bị trùng. Kiểm tra danh sách phiếu trước khi gửi lại.';
    if (!error.response) return 'Không nhận được phản hồi. Kiểm tra danh sách phiếu trước khi thử lại để tránh gửi trùng.';
  }
  return error instanceof Error ? error.message : 'Không gửi được phiếu. Nội dung của bạn vẫn được giữ lại.';
}
