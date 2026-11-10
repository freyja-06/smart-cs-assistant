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
        product_model: model?.toUpperCase() ?? 'Chưa cung cấp model',
        ...(/e10/.test(text) ? { error_code: 'E10' } : {}),
        issue_description: question,
        steps_already_tried: 'Chưa cung cấp — cần xác nhận thêm với khách hàng.',
      },
    },
  };
}