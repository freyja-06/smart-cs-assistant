# TÀI LIỆU YÊU CẦU PHẦN MỀM (SRS) — SMART CS ASSISTANT
## Software Requirements Specification (SRS) - Giai đoạn 2 (Tuần 10/11 - 17/11/2026)

---

## 1. GIỚI THIỆU & MỤC TIÊU HỆ THỐNG
Hệ thống **Smart CS Assistant** là nền tảng hỗ trợ kỹ thuật và chăm sóc khách hàng chuyên sâu cho ngành thiết bị điện máy tiêu dùng, kết hợp kiến trúc Multi-turn RAG (Retrieval-Augmented Generation) và Model Context Protocol (MCP) với PostgreSQL pgvector và Full-Text Search.

Tài liệu này xác định các yêu cầu chức năng (FR) và phi chức năng (NFR) cho đợt phát triển tăng tốc tuần 10/11 - 17/11, tập trung vào:
1. Ingestion Chunk-First & Cơ chế Xóa Sạch Cascade (`FR-KB-DELETE`).
2. Quản lý Đa Hội thoại & Ngữ cảnh Đa Lượt (`FR-CHAT-CONV`).
3. Chuẩn hóa Streaming SSE Zero-Buffering & Proxy Thời Gian Thực (`NFR-PERF-STREAM`).
4. Luồng Xác Nhận Tạo Phiếu Kỹ Thuật qua Thẻ Giao Diện (`FR-TICKET-CONFIRM`).
5. Chuẩn bị Backlog Xem Trước File Gốc (`FR-KB-VIEWER-BACKLOG`).

---

## 2. BẢNG YÊU CẦU CHỨC NĂNG (FUNCTIONAL REQUIREMENTS - FR)

### 2.1. Phân hệ Quản trị Tài liệu Tri thức (Knowledge Base)
| Mã Yêu Cầu | Tên Yêu Cầu | Mô tả Chi tiết Nghiệp vụ | Vai trò | API Endpoint Ánh xạ |
| :--- | :--- | :--- | :--- | :--- |
| **FR-KB-UPLOAD** | Bóc tách Chunk-First & Lưu DB Thô | Tiếp nhận file PDF/DOCX (max 50MB), bóc tách văn bản, cắt chunk có cấu trúc tiêu đề mục kèm đủ 6 trường metadata (`product_model`, `category`, `doc_type`, `page_number`, `file_name`, `section_title`), lưu thô vào DB trước rồi trả 202 Accepted. | Admin | `POST /api/v1/documents/upload` |
| **FR-KB-BATCH-EMBED** | Batch Embedding & SSE Progress | AI Service nhúng vector $\mathbb{R}^{768}$ theo từng batch, phát tiến độ qua SSE, hỗ trợ re-ingest an toàn không bị trùng lặp chunk. | Admin | `POST /api/v1/ingest/trigger`<br>`GET /api/v1/documents/:id/progress-stream` |
| **FR-KB-DELETE** | Xóa sạch Cascade & File Unlink | Khi Admin xóa tài liệu, hệ thống tự động xóa sạch toàn bộ các chunk con trong `document_chunks` (ON DELETE CASCADE) để không còn chunk vector mồ côi gây nhiễu Hybrid Search RRF. Đồng thời xóa file vật lý trong `./uploads/` bằng `fs.promises.unlink` bọc `try/catch` an toàn. | Admin | `DELETE /api/v1/documents/:id` |
| **FR-KB-VIEWER-BACKLOG** | Xem trước Tài liệu Gốc (Backlog) | Chuẩn bị sẵn đặc tả API phục vụ hiển thị tài liệu PDF/DOCX gốc và nhảy đến số trang trích dẫn tương ứng trên giao diện ở giai đoạn sau. | Admin/User | `GET /api/v1/documents/:id/download` |

---

### 2.2. Phân hệ Đa Hội Thoại & Trợ lý Chẩn đoán Lỗi AI (Chat & Conversations)
| Mã Yêu Cầu | Tên Yêu Cầu | Mô tả Chi tiết Nghiệp vụ | Vai trò | API Endpoint Ánh xạ |
| :--- | :--- | :--- | :--- | :--- |
| **FR-CHAT-CONV-LIST** | Danh sách Phiên Hội thoại | Lấy danh sách phiên của `req.user.id`, sắp xếp mới nhất lên đầu (`updated_at DESC`). | User, Admin | `GET /api/v1/conversations` |
| **FR-CHAT-CONV-INIT** | Tự khởi tạo Phiên Hội thoại | Nếu người dùng gửi tin nhắn mà chưa có `conversation_id`, Backend tự tạo bản ghi `chat_conversations`, lấy 50 ký tự đầu làm tiêu đề, phát sự kiện `conversation_meta` trước khi stream. | User, Admin | `POST /api/v1/chat/stream` |
| **FR-CHAT-CONV-HIST** | Lịch sử Tin nhắn Đa Lượt | Xem toàn bộ tin nhắn trong phiên kèm trích dẫn (`citations`), cảnh báo an toàn (`safety_warning`) và gợi ý hành động (`suggested_action`). Chặn truy cập trái phép nếu không thuộc user (403/404). | User, Admin | `GET /api/v1/conversations/:id/messages` |
| **FR-CHAT-MULTI-TURN** | Kế thừa Ngữ cảnh Đa Lượt (Tối đa 10 Messages) | Backend lưu user message, truy vấn tối đa 9 tin nhắn lịch sử trước đó (`history: list[ChatHistoryMessage]`) gửi kèm câu hỏi hiện tại (`query`). LangGraph chuyển thành `[HumanMessage, AIMessage, ...]` (tổng không quá 10 messages) giúp AI nhớ model máy và mã lỗi của các câu hỏi trước. | User, Admin | `POST /api/v1/chat/stream` |
| **FR-CHAT-STREAM-5EVT** | Chuẩn hóa 5 Khung Sự kiện SSE & Async Persistence | Hệ thống phát chuẩn xác 5 sự kiện: (1) `token`, (2) `citation`, (3) `safety_warning`, (4) `suggested_action`, (5) `done`. Khi stream kết thúc, lưu tin nhắn hoàn chỉnh vào bảng `chat_messages` và chỉ phát `done` sau khi lưu DB thành công. | User, Admin | `POST /api/v1/chat/stream` |
| **FR-CHAT-HYBRID-RRF** | Hybrid Search RRF cho Mã Lỗi | Tra cứu mã lỗi bằng kết hợp Full-Text Search trên cột `fts` (`tsvector`) và Vector Cosine Distance trên `document_chunks`, hợp nhất bằng công thức Reciprocal Rank Fusion. | AI Agent | `lookup_error_code` (MCP Tool) |
| **FR-CHAT-ANTI-HALLUC** | Chống Ảo giác Ngoài Tài liệu | Nếu sau khi tra cứu không có thông tin trong tài liệu hoặc similarity dưới ngưỡng, AI từ chối rõ ràng và đề xuất tạo phiếu hỗ trợ, tuyệt đối không bịa đặt quy trình kỹ thuật. | AI Agent | LangGraph System Instruction |

---

### 2.3. Phân hệ Phiếu Hỗ trợ Kỹ thuật (Support Tickets)
| Mã Yêu Cầu | Tên Yêu Cầu | Mô tả Chi tiết Nghiệp vụ | Vai trò | API Endpoint Ánh xạ |
| :--- | :--- | :--- | :--- | :--- |
| **FR-TICKET-SUGGEST** | Gợi ý Tạo Phiếu (Không tự gọi Tool) | Agent chỉ trả về sự kiện `suggested_action: "create_ticket"`, KHÔNG tự ý gọi tool tạo ticket nếu chưa có xác nhận từ khách hàng. | AI Agent | Sự kiện SSE `suggested_action` |
| **FR-TICKET-CONFIRM** | Xác nhận Tạo Phiếu từ Giao diện | Frontend hiển thị Card Xác nhận Tạo Phiếu (cho phép xem/sửa nhẹ tóm tắt sự cố). Khi khách bấm "Gửi phiếu", gọi Backend tạo bản ghi trong `support_tickets` với `status = 'open'`. | User | `POST /api/v1/tickets/confirm` |
| **FR-TICKET-LIST** | Quản lý & Lọc Danh sách Phiếu | User chỉ xem phiếu của mình; Admin xem toàn bộ phiếu trong hệ thống và lọc theo trạng thái (`open`, `in_progress`, `closed`). | User, Admin | `GET /api/v1/tickets` |
| **FR-TICKET-THREAD** | Trao đổi Riêng trong Ticket | Admin và Khách hàng trao đổi xử lý case thông qua thread riêng biệt (`ticket_messages`), không làm lẫn lộn với phiên chat AI kỹ thuật ban đầu. | User, Admin | `GET/POST /api/v1/tickets/:id/messages` |

---

## 3. CÁC YÊU CẦU PHI CHỨC NĂNG (NON-FUNCTIONAL REQUIREMENTS - NFR)

1. **NFR-PERF-STREAM (Hiệu năng Streaming & TTFT):**
   - Cấu hình bắt buộc trên đường ống SSE Backend proxy: `Content-Type: text/event-stream; charset=utf-8`, `Cache-Control: no-cache, no-transform`, `Connection: keep-alive`, `X-Accel-Buffering: no`.
   - Thời gian nhận token đầu tiên (**Time To First Token - TTFT**) phải đạt **dưới 2.0 giây** trong điều kiện mạng nội bộ.

2. **NFR-INTEGRITY-CASCADE (Toàn vẹn Dữ liệu & Xóa Sạch):**
   - Đảm bảo tính toàn vẹn cấp cơ sở dữ liệu: Foreign Key giữa `document_chunks.document_id` và `knowledge_documents.id` phải có ràng buộc `ON DELETE CASCADE`.
   - Sau khi thực hiện `DELETE /api/v1/documents/:id`, không được tồn tại bất kỳ chunk mồ côi nào trong bảng `document_chunks`.

3. **NFR-SEC-ISOLATION (Cô lập Dữ liệu Người dùng):**
   - Cơ chế RBAC kiểm tra quyền sở hữu chặt chẽ: User chỉ được đọc lịch sử hội thoại (`conversations`) và phiếu hỗ trợ (`support_tickets`) do chính `req.user.id` tạo ra. Bất kỳ nỗ lực truy cập chéo nào đều phải bị chặn với mã HTTP `403 Forbidden` hoặc `404 Not Found`.

4. **NFR-OBSERVABILITY (Truy vết & Đo lường):**
   - Hệ thống đo lường độ trễ chi tiết qua header `Server-Timing` gồm các span: `ttft`, `hybrid_search`, `llm_generate`, `total`.
