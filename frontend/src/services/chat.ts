import { api } from '../lib/api';
import { useAuthStore } from '../store/authStore';
import { readEvents } from './chatSse';
import { isProposalId } from '../lib/ticketFields';
import type {
  Conversation, ChatMessage, ChatViewMessage, Citation, SuggestedAction,
  ChatStreamEvent, ChatStreamRequest, StreamChatOptions,
} from '../types/chat';
import { MOCK_CHAT_ENABLED } from '../lib/chatMode';
import type { ChatTurn, ChatMetadata } from '../types/chat';

function normalize(value: string) {
  return value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').toLowerCase();
}
export function buildMockReply(history: ChatTurn[]): string {
  const questions = history.filter(turn => turn.role === 'user');
  const question = questions.at(-1)?.content ?? '';
  const text = normalize(question);
  const model = [...questions].reverse().map(turn => turn.content.match(/\b(?:[A-Z]{2,5}(?:-[A-Z0-9]+)+|[A-Z]{1,5}\d[A-Z0-9-]{3,})\b/i)?.[0]).find(Boolean)?.toUpperCase();
  const context = model ? `Mình đã ghi nhận model ${model} từ cuộc trò chuyện. ` : '';
  if (/^(xin chao|chao|hello|hi)[!.\s]*$/.test(text)) {
    return 'Chào bạn! Mình là Smart CS Assistant. Bạn có thể hỏi về mã lỗi, hướng dẫn sử dụng hoặc chính sách bảo hành.\n\nHãy cho mình biết loại thiết bị, hãng và mã model, rồi mô tả vấn đề đang gặp nhé.\n\nĐây là cuộc trò chuyện demo; mình chưa tra cứu tài liệu kỹ thuật thật.';
  }
  if (/cam on|thank/.test(text)) {
    return 'Rất vui được hỗ trợ bạn! Bạn có thể tiếp tục hỏi về thiết bị hoặc bấm “Cuộc trò chuyện mới” để bắt đầu tình huống khác.\n\nCác câu trả lời hiện là dữ liệu mô phỏng để thử giao diện.';
  }
  if (/bao hanh|doi tra/.test(text)) {
    return context + 'Để kiểm tra bảo hành, mình cần hãng, model, thời điểm mua và tình trạng thiết bị. Bạn chưa cần cung cấp số điện thoại hay thông tin cá nhân trong bản demo.\n\nKhi kết nối kho tài liệu, câu trả lời sẽ đối chiếu chính sách đúng sản phẩm và dẫn nguồn. Hiện mình chưa thể xác nhận thời hạn hoặc điều kiện bảo hành thực tế.';
  }
  if (/ky thuat vien|ticket|phieu ho tro|van (bi )?loi|khong khac phuc/.test(text)) {
    return context + 'Mình ghi nhận bạn muốn được hỗ trợ thêm. Bạn hãy mô tả hiện tượng, mã lỗi đang hiển thị và những bước đã thử.\n\nỞ phiên bản hoàn chỉnh, các thông tin này sẽ được tóm tắt vào phiếu hỗ trợ để bạn xác nhận trước khi gửi. Bản demo chat hiện chưa tạo phiếu và chưa liên hệ kỹ thuật viên.';
  }
  if (/e10|\boe\b|\ble\b|ma loi|bao loi/.test(text)) {
    const code = question.match(/\b(E10|OE|LE)\b/i)?.[0]?.toUpperCase();
    return context + (code ? `Mình đã nhận mã lỗi ${code}. ` : 'Mình đã ghi nhận tình huống thiết bị báo lỗi. ') +
      'Ý nghĩa mã lỗi có thể khác nhau tùy hãng và model nên cần đối chiếu đúng hướng dẫn sử dụng.\n\n' +
      (model ? 'Bạn cho mình biết hãng và hiện tượng đi kèm: lỗi xuất hiện khi nào, máy có dừng hoạt động không?' : 'Bạn cho mình biết hãng và mã model trên nhãn thiết bị nhé. Nếu chưa rõ mã lỗi, bạn có thể mô tả nội dung trên màn hình.') +
      '\n\nMình chưa có tài liệu gốc trong bản demo nên chưa kết luận nguyên nhân hoặc đưa ra thao tác sửa chữa.';
  }
  if (/huong dan|su dung|bao duong|ve sinh/.test(text)) {
    return context + 'Bạn muốn tìm hiểu cách sử dụng, vệ sinh hay bảo dưỡng thiết bị? Hãy bổ sung hãng và model để câu hỏi có đủ ngữ cảnh.\n\nKhi kho tri thức được kết nối, hệ thống sẽ trả lời theo hướng dẫn của nhà sản xuất, kèm tên tài liệu và số trang. Hiện phần này chỉ mô phỏng luồng hỏi đáp.';
  }
  return context + 'Mình đã nhận được thông tin bạn gửi. Bạn có thể bổ sung loại thiết bị, hãng/model và mô tả rõ điều bạn muốn kiểm tra không?\n\nBản demo hỗ trợ thử các tình huống: tra mã lỗi E10, hỏi bảo hành, hướng dẫn sử dụng và yêu cầu kỹ thuật viên. Câu trả lời được dựng sẵn theo tình huống, chưa phải suy luận từ AI thật.';
}
function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(new DOMException('Aborted', 'AbortError')); return; }
    const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve(); }, ms);
    function abort() {
      clearTimeout(timer);
      signal.removeEventListener('abort', abort);
      reject(new DOMException('Aborted', 'AbortError'));
    }
    signal.addEventListener('abort', abort, { once: true });
  });
}
export async function* streamChatReply(history: ChatTurn[], signal: AbortSignal): AsyncGenerator<string> {
  if (!MOCK_CHAT_ENABLED) throw new Error('Chat thật chưa được kết nối. Chức năng chat chưa khả dụng.');
  await wait(450, signal);
  const chunks = buildMockReply(history).match(/\S+\s*/g) ?? [];
  for (let index = 0; index < chunks.length; index += 3) {
    await wait(45, signal);
    yield chunks.slice(index, index + 3).join('');
  }
}

export function buildMockMetadata(history: ChatTurn[]): ChatMetadata {
  const questions = history.filter(turn => turn.role === 'user');
  const question = questions.at(-1)?.content ?? '';
  const text = normalize(question);
  if (!/e10|ky thuat vien|ticket|phieu ho tro|van (bi )?loi|khong khac phuc/.test(text)) return {};
  const model = [...questions].reverse().map(turn => turn.content.match(/\b(?:[A-Z]{1,5}-)?[A-Z]{1,5}\d[A-Z0-9-]{3,}\b/i)?.[0]).find(Boolean);
  return {
    citations: [{
      file_name: 'DEMO_Manual.pdf', page_number: 14, doc_type: 'manual',
      section_title: 'Minh họa nguồn tham khảo khi thiết bị báo lỗi',
      snippet: 'DỮ LIỆU MẪU: Ghi lại model, mã lỗi và thời điểm xuất hiện lỗi để cung cấp cho bộ phận hỗ trợ. Đây không phải trích dẫn từ tài liệu nhà sản xuất và không xác nhận nguyên nhân mã lỗi E10.',
    }],
    safety_warning: 'Không tự tháo thiết bị hoặc chạm vào bộ phận điện. Nếu có khói, mùi khét hoặc rò điện, ngừng sử dụng và liên hệ đơn vị kỹ thuật; chỉ ngắt nguồn khi có thể thực hiện an toàn.',
    suggested_action: {
      action: 'create_ticket',
      payload: {
        product_model: model?.toUpperCase(),
        ...(/e10/.test(text) ? { error_code: 'E10' } : {}),
        subject: 'Yêu cầu hỗ trợ thiết bị', description: question,
        steps_already_tried: 'Chưa cung cấp — cần xác nhận thêm với khách hàng.',
      },
    },
  };
}
// Real REST and SSE transport. Ownership always comes from the existing JWT.
export { readEvents } from './chatSse';

export async function getConversations(signal?: AbortSignal): Promise<Conversation[]> {
  return (await api.get<Conversation[]>('/conversations', { signal })).data;
}
export async function createConversation(title?: string): Promise<Conversation> {
  return (await api.post<Conversation>('/conversations', title === undefined ? {} : { title })).data;
}
export async function getMessages(conversationId: string, signal?: AbortSignal): Promise<ChatMessage[]> {
  // Backend owns history querying and chronological ordering.
  return (await api.get<ChatMessage[]>('/conversations/' + encodeURIComponent(conversationId) + '/messages', { signal })).data;
}
export async function renameConversation(conversationId: string, title: string): Promise<Conversation> {
  return (await api.patch<Conversation>('/conversations/' + encodeURIComponent(conversationId), { title })).data;
}
export async function deleteConversation(conversationId: string): Promise<void> {
  await api.delete('/conversations/' + encodeURIComponent(conversationId));
}
const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
export function isCitation(value: unknown): value is Citation {
  return object(value) && typeof value.file_name === 'string' && Number.isInteger(value.page_number) &&
    Number(value.page_number) > 0 && typeof value.doc_type === 'string' &&
    (value.section_title == null || typeof value.section_title === 'string') &&
    (value.snippet == null || typeof value.snippet === 'string');
}
export function normalizeSuggestedAction(value: unknown): SuggestedAction | null {
  if (!object(value) || value.action !== 'create_ticket' || !object(value.payload)) return null;
  const { payload, proposal_id } = value;
  const legacy = !Object.hasOwn(value, 'proposal_id');
  if (!legacy && !isProposalId(proposal_id)) return null;
  const subject = payload.subject ?? (legacy ? payload.issue_summary ?? payload.issue_description : undefined);
  const description = payload.description ?? (legacy ? payload.issue_description ?? payload.issue_summary : undefined);
  if (typeof subject !== 'string' || !subject.trim() || typeof description !== 'string' || !description.trim()) return null;
  const fields: SuggestedAction['payload'] = { subject, description };
  // Rebuild the public payload, never forwarding server-private or unknown fields.
  for (const key of ['product_model', 'error_code', 'steps_already_tried'] as const) {
    const field = payload[key];
    if (field === undefined || (legacy && field === null)) continue;
    if (typeof field !== 'string') return null;
    fields[key] = field;
  }
  return { action: 'create_ticket', ...(isProposalId(proposal_id) ? { proposal_id } : {}), payload: fields };
}
/** REST history uses camelCase citations; SSE uses snake_case. */
export function normalizeHistoryCitation(value: unknown): Citation | null {
  if (!object(value)) return null;
  const normalized = {
    file_name: value.fileName ?? value.file_name,
    page_number: value.pageNumber ?? value.page_number,
    doc_type: value.docType ?? value.doc_type,
    section_title: value.sectionTitle ?? value.section_title,
    snippet: value.snippet,
  };
  return isCitation(normalized) ? normalized : null;
}
export function toChatViewMessage(message: ChatMessage): ChatViewMessage {
  return {
    id: message.id, conversationId: message.conversationId, role: message.sender, content: message.content,
    createdAt: message.createdAt, status: 'complete',
    citations: Array.isArray(message.citations) ? message.citations.flatMap(value => { const citation = normalizeHistoryCitation(value); return citation ? [citation] : []; }) : [],
    safety_warning: message.safetyWarning,
    suggested_action: normalizeSuggestedAction(message.suggestedAction),
  };
}
export class ChatStreamError extends Error {
  readonly code: 'http' | 'protocol' | 'server' | 'network';
  readonly status?: number;
  constructor(message: string, code: ChatStreamError['code'], status?: number) {
    super(message); this.name = 'ChatStreamError'; this.code = code; this.status = status;
  }
}
function parseEvent(event: string, data: Record<string, unknown>): ChatStreamEvent | null {
  switch (event) {
    case 'conversation_meta':
      if (typeof data.conversation_id === 'string' && data.conversation_id && typeof data.title === 'string')
        return { event, data: { conversation_id: data.conversation_id, title: data.title } };
      break;
    case 'token':
      if (typeof data.content === 'string') return { event, data: { content: data.content } };
      break;
    case 'citation':
      return Array.isArray(data.citations) && data.citations.every(isCitation) ? { event, data: { citations: data.citations } } : null;
    case 'safety_warning':
      return typeof data.safety_warning === 'string' || data.safety_warning === null ? { event, data: { safety_warning: data.safety_warning } } : null;
    case 'suggested_action': {
      const action = normalizeSuggestedAction(data);
      return action ? { event, data: action } : null;
    }
    case 'done':
      if (data.status === 'completed') return { event, data: { status: 'completed' } };
      break;
    case 'error':
      return { event, data: { message: typeof data.message === 'string' ? data.message : 'Máy chủ không thể hoàn tất lượt chat.' } };
    default:
      return null; // Ignore extension events; they must never imply successful persistence.
  }
  throw new ChatStreamError('Payload không hợp lệ cho SSE event: ' + event, 'protocol');
}
/** Shared transport for callback clients and the existing generator-based Chat UI. */
export async function* streamConversation(message: string, conversationId: string | null, signal: AbortSignal): AsyncGenerator<ChatStreamEvent> {
  if (signal.aborted) return;
  const token = useAuthStore.getState().token;
  const response = await fetch((api.defaults.baseURL ?? '').replace(/\/$/, '') + '/chat/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...(token ? { Authorization: 'Bearer ' + token } : {}) },
    body: JSON.stringify({ conversation_id: conversationId, message }),
    signal,
  });
  if (signal.aborted) { await response.body?.cancel().catch(() => {}); return; }
  if (!response.ok) {
    if (response.status === 401 && token && useAuthStore.getState().token === token) useAuthStore.getState().logout();
    await response.body?.cancel().catch(() => {});
    throw new ChatStreamError('Không thể kết nối chat (HTTP ' + response.status + '). Vui lòng thử lại.', 'http', response.status);
  }
  if (!response.body) throw new ChatStreamError('Máy chủ không trả về nội dung stream.', 'protocol');
  let completed = false;
  const required = new Set(['conversation_meta', 'token', 'done', 'error']);
  for await (const frame of readEvents(response.body, signal, event => !required.has(event))) {
    if (signal.aborted) return;
    const event = parseEvent(frame.event, frame.data);
    if (!event) continue;
    if (event.event === 'error') throw new ChatStreamError(event.data.message, 'server');
    if (event.event === 'done') completed = true;
    yield event;
    if (completed) return; // done means NestJS has persisted the assistant reply.
  }
  if (!signal.aborted && !completed) throw new ChatStreamError('Kết nối kết thúc trước khi backend xác nhận lưu câu trả lời.', 'protocol');
}
/**
 * Abort resolves as "aborted" without onError. Errors call onError once, or reject
 * when no onError callback is supplied. onDone fires only for status=completed.
 */
export async function streamChatMessage(
  request: ChatStreamRequest,
  options: StreamChatOptions = {},
): Promise<'completed' | 'aborted' | 'error'> {
  const signals = [options.signal, options.abortController?.signal].filter((signal): signal is AbortSignal => !!signal);
  const controller = new AbortController();
  const abort = () => controller.abort();
  signals.forEach(signal => { signal.addEventListener('abort', abort, { once: true }); if (signal.aborted) abort(); });
  try {
    for await (const event of streamConversation(request.message, request.conversation_id, controller.signal)) {
      if (controller.signal.aborted) return 'aborted';
      switch (event.event) {
        case 'conversation_meta': await options.onConversationMeta?.(event.data); break;
        case 'token': await options.onToken?.(event.data); break;
        case 'citation': await options.onCitation?.(event.data); break;
        case 'safety_warning': await options.onSafetyWarning?.(event.data); break;
        case 'suggested_action': await options.onSuggestedAction?.(event.data); break;
        case 'done': await options.onDone?.(event.data); return 'completed';
      }
    }
    return 'aborted';
  } catch (cause) {
    if (controller.signal.aborted) return 'aborted';
    const error = cause instanceof Error ? cause : new ChatStreamError('Không thể đọc stream.', 'network');
    if (!options.onError) throw error;
    await options.onError(error);
    return 'error';
  } finally { signals.forEach(signal => signal.removeEventListener('abort', abort)); }
}
