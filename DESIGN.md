# Smart CS Assistant — Design Overview

> Tài liệu điều hướng nhanh. Chi tiết đầy đủ (ERD, MCP tool schema, API contract, luồng nghiệp vụ) nằm ở:
> - [`docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md`](./docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md) — Business logic, Data Model, MCP Tools, API Contracts, Hạn chế đã biết
> - [`docs/superpowers/specs/2026-10-24-progressive-integration-architecture.md`](./docs/superpowers/specs/2026-10-24-progressive-integration-architecture.md) — Kiến trúc tích hợp theo Phase, Database Schema, Docker Compose

## Kiến trúc tổng thể

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Frontend  │────▶│   Backend   │────▶│ AI Service  │
│ React+Vite  │ SSE │   NestJS    │ SSE │   FastAPI   │
│   Port 5173 │     │   Port 3000 │     │   Port 8000 │
└─────────────┘     └──────┬──────┘     └──────┬──────┘
                           │                   │
                           └────────┬──────────┘
                                    │
                           ┌────────▼──────────┐
                           │   PostgreSQL      │
                           │   + pgvector      │
                           │   Port 5432       │
                           └───────────────────┘
```

- **Frontend**: Customer Chat Portal (SSE streaming, citation, safety warning) + Admin Dashboard (upload tài liệu, quản lý Ticket).
- **Backend (NestJS)**: Orchestrator — Auth (JWT, role `admin`/`user`), Product/Document/Ticket, async ingestion đơn giản, forward SSE từ AI Service.
- **AI Service (FastAPI)**: LangGraph Agent (1 node ReAct/Tool-calling) + MCP Server (4 tools), LLM/Embedding qua Factory Pattern (`AgentService`/`BaseEmbeddingService` làm abstraction; LLM đổi qua `LLM_PROVIDER`=`ollama`/`google`/`other`, Embedding đổi qua `EMBEDDING_PROVIDER`=`ollama`/`google`).
- **Database**: PostgreSQL + pgvector, 1 container duy nhất (relational + vector).

## Decision Log (rút gọn)

| Hạng mục | Quyết định |
| :--- | :--- |
| Vector DB | pgvector, gộp vào Postgres |
| LLM/Embedding Provider | Factory Pattern, đổi qua `.env`: `LLM_PROVIDER` (`ollama`\|`google`\|`other`, `other` = endpoint OpenAI-compatible mặc định shopaikey.com), `EMBEDDING_PROVIDER` (`ollama`\|`google`) |
| Auth | JWT, 2 role: `admin`, `user` |
| Mã lỗi kỹ thuật | Không tách bảng riêng; Hybrid Search (keyword + vector) trên `document_chunks` |
| Schema vector chunks | 1 bảng chung `document_chunks`, metadata JSONB |
| Câu hỏi ngoài phạm vi | AI từ chối rõ ràng + gợi ý tạo Ticket (chống hallucination) |
| Ingestion bất đồng bộ | Async đơn giản (không Redis/BullMQ), cột `status`/`progress` + polling |
| LangGraph Agent | 1 Agent node (ReAct/Tool-calling) bind tất cả MCP tools |
| Safety Warning | Dựa vào System Prompt, không có node hậu kiểm bắt buộc |
| Nhận diện Product Model | AI tự nhận diện qua NLU, không cần dropdown |
| Trigger tạo Ticket | Agent gợi ý, phải có xác nhận của khách trên UI |
| Luồng xử lý Ticket | Lưu DB, Admin đổi status thủ công, không auto-assign/notify |
| Admin reply Ticket | Thread riêng trên từng Ticket, tách biệt chat AI gốc |
| Nhận tin Admin reply | Polling đơn giản, không WebSocket/SSE riêng |
| ORM Backend | TypeORM (giữ nguyên từ Phase 1) |

Chi tiết trade-off từng mục: xem Mục 1 của spec business-logic.

## Luồng nghiệp vụ cốt lõi (Cập nhật tuần 10/11 - 17/11)

**A — Ingestion Chunk-First & Cơ chế Xóa Cascade Clean (`DELETE /api/v1/documents/:id`):**
1. Admin upload file PDF/DOCX qua `POST /api/v1/documents/upload`.
2. Backend bóc tách nội dung (`pdf-parse`/`mammoth`), cắt chunk theo cấu trúc tiêu đề (`section_title`) kèm đủ 6 trường metadata (`product_model`, `category`, `doc_type`, `page_number`, `file_name`, `section_title`).
3. Backend lưu các chunk thô (`embedding = null`) vào bảng `document_chunks` trước và trả về `202 Accepted` ngay để không chặn UI.
4. AI Service kích hoạt batch embedding $\mathbb{R}^{768}$ qua `/api/v1/ingest/trigger` và phát tiến độ qua SSE. Nếu re-ingest tài liệu, AI Service tự dọn sạch chunk cũ để tránh trùng lặp.
5. **Cơ chế Xóa Sạch (`DELETE /api/v1/documents/:id`):** Kiểm tra tồn tại trong `knowledge_documents`, tự động xóa sạch toàn bộ các chunk con trong `document_chunks` qua khóa ngoại `ON DELETE CASCADE` (loại bỏ 100% chunk vector mồ côi làm nhiễu kết quả Hybrid Search), xóa bản ghi tài liệu và thực hiện `fs.promises.unlink` xóa file vật lý an toàn trong khối `try/catch`.
6. **Backlog Viewer:** Tính năng PDF Viewer theo trang trích dẫn được đưa vào backlog giai đoạn sau (chuẩn bị sẵn endpoint `GET /api/v1/documents/:id/download`).

**B — Chat Đa Hội thoại Streaming SSE & Nhớ Ngữ cảnh Đa Lượt:**
1. Mỗi cuộc trò chuyện gắn liền với phiên `chat_conversations` (quản lý qua `ConversationsModule`).
2. Khách gửi tin nhắn qua `POST /api/v1/chat/stream`. Nếu chưa có `conversation_id`, Backend tự tạo bản ghi mới với tiêu đề lấy từ 50 ký tự đầu và phát sự kiện `conversation_meta`.
3. Backend truy vấn **8-10 tin nhắn gần nhất** trong `chat_messages` nạp vào mảng `history` gửi sang AI Service.
4. LangGraph ReAct Agent kế thừa ngữ cảnh, gọi 4 MCP tools, chạy Hybrid Search RRF kết hợp Full-Text Search (`tsvector`) và Vector Cosine Distance trên `document_chunks`.
5. Chuẩn hóa 5 khung sự kiện SSE zero-buffering (`X-Accel-Buffering: no`, TTFT < 2s) truyền về Frontend: `token`, `citation`, `safety_warning`, `suggested_action`, `done`.
6. Lưu tin nhắn `assistant` kèm đầy đủ metadata (`citations`, `safety_warning`, `suggested_action`) vào DB khi nhận `event: done`.

**C — Luồng Xác nhận Phiếu Hỗ trợ Kỹ thuật (`POST /api/v1/tickets/confirm`):**
1. Agent chỉ *gợi ý* `suggested_action: "create_ticket"`, KHÔNG tự gọi tool tạo ticket.
2. Frontend hiển thị Card Xác nhận Tạo Phiếu ngay dưới tin nhắn AI.
3. Khi khách hàng bấm "Gửi phiếu hỗ trợ", Frontend gọi `POST /api/v1/tickets/confirm` tạo bản ghi trong bảng `support_tickets` với `status = 'open'`.
4. Admin quản lý phiếu tại `/admin/tickets` (`GET /api/v1/tickets`), cập nhật trạng thái (`PATCH /api/v1/tickets/:id/status`) và phản hồi trong thread riêng (`ticket_messages`). Khách nhận tin phản hồi qua polling.

## Hạn chế đã biết

- Safety Warning phụ thuộc hoàn toàn vào prompt, không có node hậu kiểm bắt buộc.
- Nhận diện Product Model qua NLU có thể sai với tên model gần giống.
- Async ingestion không có retry tự động.
- Dimension embedding cố định `vector(768)` — đổi provider giữa kỳ cần re-embed toàn bộ dữ liệu.

Chi tiết đầy đủ: xem Mục 7 của spec business-logic.
