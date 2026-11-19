import axios from 'axios';
import { api } from '../lib/api';
import type { ConfirmTicketInput, CreateTicketInput, SupportTicket, TicketDetail, TicketList, TicketListParams, TicketMessage, TicketMessagePage, TicketStatus } from '../types/ticket';

function object(value: unknown): value is Record<string, unknown> { return !!value && typeof value === 'object' && !Array.isArray(value); }
function ticket(value: unknown): SupportTicket {
  if (!object(value) || typeof value.id !== 'string' || !value.id || typeof value.subject !== 'string' || typeof value.status !== 'string' || !['open', 'in_progress', 'closed'].includes(value.status) || typeof value.createdAt !== 'string')
    throw new Error('Phản hồi phiếu Ticket thiếu thông tin. Cần đối chiếu DTO với backend.');
  return value as unknown as SupportTicket;
}
function detail(value: unknown): TicketDetail {
  const row = ticket(value);
  if (!object(value) || typeof value.description !== 'string') throw new Error('Chi tiết Ticket thiếu mô tả.');
  return { ...row, description: value.description };
}
function message(value: unknown): TicketMessage {
  if (!object(value) || typeof value.id !== 'string' || !['user', 'admin'].includes(String(value.sender)) || typeof value.content !== 'string' || typeof value.createdAt !== 'string' || (value.senderUserId !== null && typeof value.senderUserId !== 'string')) throw new Error('Tin nhắn Ticket chưa đúng contract.');
  return value as unknown as TicketMessage;
}
function listParams(params?: TicketListParams) { return params ? { status: params.status, page: params.page, limit: params.limit } : undefined; }
async function postWithOptionalKey<T>(url: string, body: unknown, key?: string) {
  const response = key ? await api.post<T>(url, body, { headers: { 'Idempotency-Key': key } }) : await api.post<T>(url, body);
  return response.data;
}
export const ticketsApi = {
  confirm: async (input: ConfirmTicketInput, idempotencyKey?: string): Promise<SupportTicket> => {
    const { proposal_id, subject, description, product_model, error_code, steps_already_tried } = input;
    return ticket(await postWithOptionalKey('/tickets/confirm', { proposal_id, subject, description, ...(product_model ? { product_model } : {}), ...(error_code ? { error_code } : {}), ...(steps_already_tried ? { steps_already_tried } : {}) }, idempotencyKey));
  },
  create: async (input: CreateTicketInput, idempotencyKey?: string): Promise<SupportTicket> => ticket(await postWithOptionalKey('/tickets', input, idempotencyKey)),
  getAll: async (paramsOrSignal?: TicketListParams | AbortSignal, signal?: AbortSignal): Promise<TicketList> => {
    const params = paramsOrSignal instanceof AbortSignal ? undefined : paramsOrSignal;
    const requestSignal = paramsOrSignal instanceof AbortSignal ? paramsOrSignal : signal;
    const options = params ? { params: listParams(params), signal: requestSignal } : { signal: requestSignal };
    const { data } = await api.get('/tickets', options);
    if (!object(data) || !Array.isArray(data.data) || typeof data.total !== 'number') throw new Error('Danh sách Ticket chưa đúng contract. Cần đối chiếu DTO với backend.');
    return { data: data.data.map(ticket), total: data.total };
  },
  getById: async (id: string, signal?: AbortSignal): Promise<TicketDetail> => detail((await api.get('/tickets/' + encodeURIComponent(id), { signal })).data),
  getMessages: async (id: string, params?: { page?: number; limit?: number }, signal?: AbortSignal): Promise<TicketMessagePage> => {
    const { data } = await api.get('/tickets/' + encodeURIComponent(id) + '/messages', { params, signal });
    if (!object(data) || !Array.isArray(data.data) || typeof data.total !== 'number') throw new Error('Luồng trao đổi Ticket chưa đúng contract.');
    return { data: data.data.map(message).reverse(), total: data.total };
  },
  addMessage: async (id: string, content: string): Promise<TicketMessage> => message((await api.post('/tickets/' + encodeURIComponent(id) + '/messages', { content })).data),
  updateStatus: async (id: string, status: TicketStatus): Promise<SupportTicket> => ticket((await api.patch('/tickets/' + encodeURIComponent(id) + '/status', { status })).data),
};
export function ticketError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 404) return 'API phiếu hỗ trợ chưa khả dụng hoặc phiếu không còn tồn tại.';
    if (error.response?.status === 403) return 'Tài khoản này không được phép thực hiện thao tác trên phiếu hỗ trợ.';
    if (error.response?.status === 401) return 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.';
    if (error.response?.status === 400) return 'Thông tin chưa hợp lệ. Kiểm tra tiêu đề, nội dung và các trường tùy chọn.';
    if (error.response?.status === 409) return 'Yêu cầu bị trùng hoặc trạng thái phiếu đã thay đổi. Hãy tải lại trước khi thử lại.';
    if (!error.response) return 'Không nhận được phản hồi. Nội dung của bạn vẫn được giữ lại; hãy kiểm tra phiếu trước khi gửi lại.';
  }
  return error instanceof Error ? error.message : 'Không gửi được phiếu. Nội dung của bạn vẫn được giữ lại.';
}
