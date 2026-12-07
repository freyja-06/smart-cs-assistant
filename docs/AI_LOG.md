# AI Usage Log (Nhật ký sử dụng AI)

> Ghi nhận các phiên phân tích, chẩn đoán lỗi và triển khai có hỗ trợ AI trong dự án **Smart CS Assistant**.

---

## 2026-12-08 — Tối ưu luồng SSE Streaming đầu–cuối (AI Service → Backend → Frontend)

- **Nhánh:** `main`
- **Vấn đề / Yêu cầu:** Kiểm tra luồng stream từ `ai-service` qua `backend` tới `frontend` do khi test thực tế thường thấy bị idle rồi “bụp” một phát render ra câu trả lời như bị nghẽn, sau đó triển khai sửa trên cả 3 service và chạy lại đầy đủ CI (lint, test, build).
- **Nguyên nhân gốc đã xác định:**
  1. **Frontend (nút thắt chính):**
     - `useChatStore` dùng `persist(sessionStorage)` ghi đồng bộ `JSON.stringify(threads)` trên **mỗi token** (`appendToken`).
     - `Chat.tsx` và `ChatMarkdown.tsx` không dùng `React.memo`, khiến mọi tin nhắn cũ bị re-render và re-parse Markdown trên mỗi token, cộng thêm ép reflow `scrollHeight`.
     - `chatSse.ts` / `Chat.tsx` rút toàn bộ các SSE frame về chung 1 TCP chunk trong microtask mà không có bộ điều tiết hiển thị theo `requestAnimationFrame`, kết hợp automatic batching của React 19 tạo cảm giác “bụp” từng mảng lớn.
  2. **Backend (NestJS):**
     - `parseSseStream` bỏ qua `: ping` từ `ai-service` và Backend không phát SSE keep-alive heartbeat khi chờ retrieval/LLM; chưa set tường minh `res.socket?.setNoDelay(true)`.
     - Forward nguyên `{"content", "token"}` từ AI Service làm nhân đôi dung lượng mỗi token frame.
     - `parseSseStream` chưa flush `TextDecoder` ở EOF và chưa xử lý chuẩn `\r` đơn lẻ hoặc `\r\n` bị cắt ngang chunk.
  3. **AI Service (FastAPI + LangGraph):**
     - `RequestLoggingMiddleware` dùng `BaseHTTPMiddleware` bọc `EventSourceResponse` qua memory stream trung gian và ghi sai `latency_ms` của SSE (chỉ đo thời điểm mở header).
     - `answer_synthesizer_node` khi gặp output rỗng từ LLM không emit chuỗi fallback ra SSE stream (`_write_custom`).
     - `chat_stream` chưa ghi structured log tổng kết (`ttft_ms`, `stream_total_ms`, `token_count`).
- **Thay đổi đã triển khai:**
  - **AI Service:**
    - `ai-service/app/core/middleware.py`: Chuyển `RequestLoggingMiddleware` sang pure ASGI middleware (bỏ `BaseHTTPMiddleware`), giữ nguyên `X-Request-ID` và `Server-Timing`, đo đúng latency kết thúc stream.
    - `ai-service/app/services/agents/graph/nodes.py`: Emit fallback text qua `_write_custom` khi `answer_synthesizer_node` nhận output rỗng.
    - `ai-service/app/api/chat.py`: Bổ sung structured log `Chat stream completed` (`request_id`, `conversation_id`, `ttft_ms`, `stream_total_ms`, `token_count`).
    - Tests: `ai-service/tests/unit/test_phase4_graph_and_streaming.py`, `ai-service/tests/test_server_timing_observability.py`.
  - **Backend:**
    - `backend/src/modules/chat/chat.controller.ts`: Gọi `res.socket?.setNoDelay?.(true)`, flush khung SSE qua helper `writeFrame`, phát heartbeat `: ping\n\n` mỗi 15s (`SSE_KEEPALIVE_INTERVAL_MS`) và dọn dẹp timer trong `finally`.
    - `backend/src/modules/chat/chat.service.ts`: Chuẩn hóa payload `token` về `{"content": ...}` và bỏ qua frame rỗng.
    - `backend/src/common/sse.ts`: Xử lý `\r\n` cắt ngang chunk, `\r` đơn lẻ và flush `TextDecoder` ở EOF.
    - Tests: `backend/src/common/sse.spec.ts`, `backend/src/modules/chat/chat.service.spec.ts`, `backend/src/modules/chat/chat.controller.spec.ts`.
  - **Frontend:**
    - `frontend/src/lib/streamSmoother.ts`: Bộ đệm rAF (`createStreamSmoother`) điều tiết hiển thị token mượt theo frame (bảo toàn cặp UTF-16 surrogate/emoji).
    - `frontend/src/components/ChatMarkdown.tsx`: Bọc `React.memo`.
    - `frontend/src/pages/Chat.tsx`: Tách `ChatMessageItem` bọc `React.memo`, tách state text đang stream khỏi `sessionStorage` persist trong suốt quá trình nhận token (chỉ commit vào `useChatStore` 1 lần khi `done`/`stop`/`error`/`unmount`), và throttle auto-scroll bằng `requestAnimationFrame`.
    - Tests: `frontend/src/streamSmoother.test.tsx`.
- **Kết quả kiểm thử & CI (Local):**
  - **AI Service:** `black --check`, `isort --check-only`, `flake8` pass (0 lỗi); `pytest tests/ -v --cov=app` đạt **523 passed, 0 failed** (coverage 89%).
  - **Backend:** `npm run lint` (0 cảnh báo, 0 lỗi), `npm run test` (**33/33 files, 280 passed**, 8 skipped), `npm run build` pass.
  - **Frontend:** `npm run lint` (0 cảnh báo, 0 lỗi), `npm run test` (**17/17 files, 163 passed**), `npm run build` (`tsc -b && vite build`) pass.
