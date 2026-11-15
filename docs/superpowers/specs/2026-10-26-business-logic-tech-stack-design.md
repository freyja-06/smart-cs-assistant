# Thiết kế chi tiết Business Logic & Tech Stack – Smart CS Assistant

*Tài liệu bổ sung và cụ thể hoá cho `phân công.md`, chốt các quyết định kỹ thuật, phân quyền Use Case, Database Schema và API Contract đồng nhất giữa Tài liệu – Frontend – Backend – AI Service.*

---

## 0. Bối cảnh

Phase 1 skeleton đã có sẵn và được chuẩn hóa:
- NestJS backend với Auth (`JWT` + `RBAC`) và CRUD Products đầy đủ (`GET`, `POST`, `PATCH`, `DELETE /api/v1/products`, TypeORM, `product.entity.ts`, `user.entity.ts`).
- React + Vite + Tailwind frontend với `CustomerLayout` (`/products`, `/chat`, `/tickets`) và `AdminLayout` (`/admin/products`, `/admin/documents`, `/admin/tickets`, `/admin/chat`).
- FastAPI AI Service cung cấp REST API nội bộ (`/api/v1/ingest`, `/api/v1/chat/stream`) và 4 MCP Tools.
- PostgreSQL + pgvector, Docker Compose 4 container.

Tài liệu này mở rộng toàn bộ business logic (Auth, Products, Ingestion, Chat/RAG, Ticket) và chốt các quy ước API Contract giữa các thành phần.

---

## 1. Các quyết định chốt (Decision Log)

| Hạng mục | Quyết định | Lý do / Trade-off |
| :--- | :--- | :--- |
| Vector DB | **pgvector**, gộp vào 1 container Postgres duy nhất | Giảm số container, đủ hiệu năng cho quy mô 15-25 tài liệu demo |
| Embedding & LLM Provider | **Factory Pattern**, chuyển đổi linh hoạt giữa `shopaikey` (OpenAI-compatible) và **Ollama local** qua `.env` | Không phụ thuộc cứng 1 nhà cung cấp, dễ demo offline khi cần |
| Auth & Phân quyền Use Case | JWT, 2 role: `admin`, `user` (customer). **Admin được sử dụng toàn bộ Use Case của Customer** (xem danh mục thiết bị, mở phiên chat hỗ trợ tại `/admin/chat`, hỏi đáp AI kèm Citations & Safety Warning) **ngoại trừ Use Case Xác nhận tạo phiếu hỗ trợ** (`POST /api/v1/tickets/confirm` chỉ dành cho `user`) | Giúp Admin trực tiếp kiểm thử chất lượng RAG/AI ngay trên giao diện mà không làm lệch nghiệp vụ tạo phiếu hỗ trợ của khách hàng |
| Quản lý danh mục thiết bị (Products) | User & Admin xem danh mục (`/products`, `/admin/products`); **Admin** có quyền Thêm / Sửa / Xóa (`POST`, `PATCH`, `DELETE /api/v1/products/:id`) | Đảm bảo đầy đủ CRUD quản trị thiết bị cho Admin và chặn `403 Forbidden` đối với User thường |
| Lưu mã lỗi kỹ thuật | **Không tách bảng riêng**; tra cứu bằng **Hybrid Search** (keyword/structured match + vector semantic) trên `document_chunks` | Cách trình bày mã lỗi trong Manual đa dạng, không theo khuôn cố định; hybrid giảm rủi ro miss cả 2 chiều |
| Schema vector chunks | **1 bảng chung** `document_chunks` (metadata JSONB) cho cả Manual & Policy | Đơn giản, dễ mở rộng thêm loại tài liệu mới sau này |
| Xử lý câu hỏi ngoài phạm vi | AI **từ chối trả lời rõ ràng** + gợi ý tạo Ticket | Chống ảo giác (hallucination), đúng yêu cầu Faithfulness của đề bài |
| Xử lý bất đồng bộ ingestion | **Async đơn giản** (không Redis/BullMQ), gọi Internal REST API `POST /api/v1/ingest`, dùng cột `status`/`progress` + polling | Đủ cho quy mô bài tập lớn (15-25 file); tiết kiệm thời gian dev cho RAG/MCP |
| Thiết kế LangGraph Agent | **1 Agent node** (ReAct / Tool-calling) duy nhất bind tất cả 4 MCP tools | Linh hoạt hơn routing cứng, giảm số lượt gọi LLM |
| Safety Warning (cảnh báo an toàn) | Dựa hoàn toàn vào **System Prompt**, không có node hậu kiểm bắt buộc chèn | Đơn giản hoá; rủi ro LLM bỏ qua được ghi nhận vào mục Hạn chế (TV5 đánh giá định lượng) |
| Nhận diện Product Model | AI **tự nhận diện qua NLU** trong câu hỏi/lịch sử hội thoại, không cần dropdown chọn thủ công | UX mượt hơn; rủi ro nhận sai model tên gần giống được ghi nhận vào mục Hạn chế |
| Trigger tạo Support Ticket | Agent **gợi ý** hành động (`suggested_action: "create_ticket"`), nhưng phải có **xác nhận của khách (`user`) trên UI** mới thực sự gọi `POST /api/v1/tickets/confirm` để tạo Ticket | Tuân thủ nguyên tắc bất biến trong `AGENTS.md`: tránh AI tự động tạo ticket nhầm khi khách chỉ đang hỏi thêm |
| Luồng xử lý Ticket | Đơn giản: lưu DB, Admin xem & đổi status thủ công (`open → in_progress → closed`), không gán Agent, không notify tự động | Đủ minh chứng giá trị nghiệp vụ mà không kéo dài thời gian dev ngoài trọng tâm AI/RAG |
| Vị trí Admin reply Ticket | **Thread riêng trên từng Ticket** (`ticket_messages`), tách biệt với cuộc hội thoại chat AI gốc | Rõ ràng về mặt nghiệp vụ: AI tư vấn kỹ thuật, Admin xử lý case leo thang |
| Nhận tin Admin reply | **Polling đơn giản** (`GET /api/v1/tickets/:id/messages`), không dùng WebSocket/SSE riêng | Giảm độ phức tạp hạ tầng, đủ cho quy mô demo |
| ORM Backend | **Giữ nguyên TypeORM** (đã dùng từ Phase 1) | Không tốn công refactor entity hiện có, nhất quán decorator-style với NestJS |

---

## 2. Luồng nghiệp vụ cốt lõi (Core Business Flows)

### Flow A — Admin quản lý thiết bị & nạp tài liệu kỹ thuật (Products CRUD & Ingestion Chunk-First)

1. Admin đăng nhập → vào Admin Dashboard:
   - Tại `/admin/products`: Admin xem danh sách, thêm mới (`POST /api/v1/products`), cập nhật (`PATCH /api/v1/products/:id`) hoặc xóa thiết bị (`DELETE /api/v1/products/:id`).
   - Tại `/admin/documents`: Admin chọn Product (model máy) → kéo-thả upload file PDF/DOCX (Manual hoặc Policy) qua `POST /api/v1/documents/upload`.
2. NestJS lưu file vào disk/volume (`./uploads/<file_path>`), tạo record `knowledge_documents` với `status = 'pending'`, bóc tách text (`pdf-parse` / `mammoth`), cắt chunks theo cấu trúc tiêu đề (`section_title`) kèm đủ 6 trường metadata (`product_model`, `category`, `doc_type`, `page_number`, `file_name`, `section_title`), lưu toàn bộ chunk thô (`embedding = null`) vào bảng `document_chunks` trước.
3. NestJS trả response ngay (`HTTP 202 Accepted`) để không treo UI.
4. NestJS kích hoạt bất đồng bộ sang AI Service qua Internal REST API `POST /api/v1/ingest/trigger` (kèm `document_id`, `total_chunks`, `metadata`).
5. AI Service chạy batch embedding $\mathbb{R}^{768}$ (qua Factory: `shopaikey` hoặc `ollama`) cập nhật cột `embedding` cho từng chunk trong `document_chunks` và phát tiến độ qua SSE (`GET /api/v1/ingest/stream/{document_id}`).
   - *Cơ chế Re-ingest an toàn*: Nếu re-ingest tài liệu, AI Service tự dọn sạch chunk cũ của `document_id` để không bị duplicate.
6. NestJS lắng nghe SSE tiến độ từ AI Service, cập nhật `knowledge_documents.status` (`processing` → `completed`/`failed`) và `progress` (0-100%).
7. Frontend theo dõi tiến độ qua SSE `GET /api/v1/documents/:id/progress-stream` hoặc polling `GET /api/v1/documents/:id/status` để hiển thị Indexing Progress Bar.

```mermaid
flowchart TD
    A([Admin đăng nhập]) --> B[Admin Dashboard]
    B --> C[Chọn Product Model]
    C --> D[Upload PDF / DOCX<br/>Manual hoặc Policy]

    D --> E[Frontend gửi request<br/>POST /api/v1/documents/upload]
    E --> F[Lưu file vào Disk ./uploads]
    F --> G[Bóc tách text pdf-parse / mammoth<br/>Cắt chunk theo cấu trúc tiêu đề]
    G --> H[Gắn đủ 6 trường metadata<br/>Lưu chunk thô embedding=NULL vào DB]
    H --> I[(PostgreSQL<br/>knowledge_documents & document_chunks)]
    I --> J["status = pending, progress = 0%"]

    J --> K[Trả HTTP 202 Accepted]
    K --> L[Frontend kết nối SSE<br/>/documents/:id/progress-stream]

    J -. Backend kích hoạt ngầm .-> M["POST /api/v1/ingest/trigger<br/>AI Service (Internal REST)"]
    M --> N[AI Service chạy Batch Embedding R^768<br/>Factory: ShopAIKey hoặc Ollama]
    N --> O[(Cập nhật embedding<br/>vào document_chunks)]
    N --> P[AI Service phát SSE progress<br/>0% -> 100%]
    P --> Q[NestJS cập nhật knowledge_documents<br/>status = completed, progress = 100%]
    P --> L
    
    M -. Lỗi xử lý .-> R["status = failed<br/>Lưu error_message"]

    L --> S{Trạng thái tiến độ}
    S -->|progress < 100%| L
    S -->|completed| T([Hiển thị thành công 100%])
    S -->|failed| U([Hiển thị thông báo lỗi])

    classDef frontend fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef backend fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef storage fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef ai fill:#f3e8ff,stroke:#9333ea,color:#581c87
    classDef error fill:#fee2e2,stroke:#dc2626,color:#991b1b

    class A,B,C,D,L,S,T,U frontend
    class E,F,G,H,K,Q backend
    class I,J,O storage
    class M,N,P ai
    class R error
```

### Flow B — Khách hàng (hoặc Admin kiểm thử) chat & chẩn đoán lỗi (Chat & Diagnosis)

1. Người dùng đăng nhập (JWT):
   - **Customer (`user`)** vào `/chat` (hoặc xem thiết bị tại `/products`).
   - **Admin (`admin`)** vào `/admin/chat` để kiểm thử chất lượng RAG ngay trên giao diện quản trị.
2. Khi gửi câu hỏi (ví dụ: *"Máy giặt Inverter của tôi báo lỗi E10 và không xả nước"*), NestJS quản lý phiên hội thoại `chat_conversations`:
   - Nếu chưa có `conversation_id`: Tự tạo bản ghi mới với tiêu đề lấy từ 50 ký tự đầu (`title = message.slice(0, 50)`), gắn với `user_id = req.user.id`, và phát ngay sự kiện mở đầu `event: conversation_meta` xuống client.
   - Nếu có `conversation_id`: Kiểm tra sự tồn tại (404) và quyền sở hữu (403 nếu không thuộc về `req.user.id`).
3. **Lưu tin nhắn người dùng (User Message Persistence):**
   - NestJS lưu tin nhắn của khách hàng (`sender = 'user'`, `content = message`) vào bảng `chat_messages` **trước khi gọi AI Service**.
4. **Truy vấn lịch sử hội thoại (History Retrieval - Tối đa 9 tin nhắn):**
   - NestJS truy vấn tối đa **9 tin nhắn gần nhất** trước đó từ `chat_messages` (loại trừ tin nhắn hiện tại vừa lưu): `ORDER BY created_at DESC LIMIT 9`, đảo ngược thành thứ tự cũ $\rightarrow$ mới.
   - NestJS gọi sang AI Service `POST /api/v1/chat/stream` với payload `{ conversation_id, history: [<=9 messages], query: message }`. Câu hỏi hiện tại (`query`) là message thứ 10; tổng context trong LangGraph Agent $\le 10$ messages.
5. AI Service (LangGraph Agent — 1 node ReAct/Tool-calling, hoàn toàn Stateless):
   - Tự nhận diện `product_model` và mã lỗi qua NLU từ câu hỏi hoặc kế thừa từ các lượt trước trong `history` (Query Rewriting).
   - Gọi các MCP tools phù hợp: `search_user_manuals`, `lookup_error_code` (hybrid search), `check_warranty_policy`.
   - Tổng hợp context, stream 5 sự kiện SSE nghiệp vụ: `token` (từng token, TTFT < 2s), `citation` (file + số trang), `safety_warning` (qua system prompt), `suggested_action` (nếu vượt khả năng tự sửa), `done` (`status: "completed"`).
6. **Proxy SSE & Asynchronous Persistence tại NestJS:**
   - NestJS buffer và parse các frame SSE theo delimiter `\n\n` (xử lý việc frame bị phân mảnh qua nhiều network chunks), chuyển tiếp ngay xuống Frontend với header `X-Accel-Buffering: no`.
   - Đồng thời tích lũy nội dung và thu thập metadata (`citations`, `safety_warning`, `suggested_action`).
   - Sau khi AI Service báo hoàn tất (`event: done`), NestJS thực hiện ghi DB bất đồng bộ: lưu 1 bản ghi `chat_messages` (`sender = 'assistant'`), cập nhật `chat_conversations.updated_at = NOW()`.
   - Chờ lưu DB thành công mới phát sự kiện `event: done` xuống Frontend. Tuyệt đối không giữ mở transaction DB trong thời gian LLM stream.
7. **Xác nhận tạo phiếu hỗ trợ (Chỉ áp dụng cho Customer `user`)**:
   - Nếu khách xác nhận đã thử các bước mà vẫn lỗi → Agent trả về `suggested_action: "create_ticket"` kèm payload đã chuẩn bị (Agent **không tự gọi** tool tạo ticket).
   - Frontend hiển thị nút xác nhận cho Customer → khi khách bấm, Frontend gọi `POST /api/v1/tickets/confirm` ở Backend → Backend tạo `support_tickets` với `status = 'open'`.

### Flow C — Admin xử lý Support Ticket

1. Admin vào `/admin/tickets` → gọi `GET /api/v1/tickets` xem toàn bộ danh sách phiếu hỗ trợ (kèm: mã lỗi, model máy, các bước AI đã gợi ý).
2. Admin đổi `status` thủ công (`open` → `in_progress` → `closed`) qua `PATCH /api/v1/tickets/:id/status`.
3. Admin gửi reply trong **thread riêng của Ticket** (`POST /api/v1/tickets/:id/messages`), không gộp vào chat AI gốc.
4. Customer vào trang `/tickets` ("Ticket của tôi") → polling `GET /api/v1/tickets/:id/messages` để thấy reply mới từ Admin và phản hồi lại.

---

## 3. Data Model (ERD 8 Bảng)

```
users
├── id (PK, uuid)
├── email (unique)
├── password_hash
├── full_name
├── role              ENUM('admin', 'user')
├── created_at, updated_at

products
├── id (PK, uuid)
├── model_code        (unique, ví dụ "WM-INV-X200")
├── name
├── category          ENUM('washing_machine', 'air_conditioner', 'fryer', 'network_device', 'refrigerator', 'tv', 'other')
├── manufacturer
├── description
├── created_at, updated_at

knowledge_documents
├── id (PK, uuid)
├── product_id (FK -> products, nullable nếu Policy không gắn 1 model cụ thể)
├── doc_type          ENUM('manual', 'guide', 'faq', 'safety', 'catalog', 'dimensions', 'warranty_policy', 'other')
├── file_name
├── file_path
├── status            ENUM('pending', 'processing', 'completed', 'failed')
├── progress          int (0-100)
├── uploaded_by (FK -> users)
├── error_message     (nullable)
├── created_at, updated_at

document_chunks
├── id (PK, uuid)
├── document_id (FK -> knowledge_documents, ON DELETE CASCADE)
├── content           text
├── embedding         vector(768) NOT NULL   -- pgvector
├── metadata          jsonb  { product_model, category, doc_type, page_number, file_name, section_title }
├── created_at

chat_conversations
├── id (PK, uuid)
├── user_id (FK -> users)  -- Hỗ trợ cả role 'user' (/chat) và 'admin' (/admin/chat)
├── title varchar(255) default 'Cuộc trò chuyện mới'
├── product_id (FK -> products, nullable — AI tự nhận diện trong lúc chat)
├── status            ENUM('active', 'closed')
├── created_at, updated_at

chat_messages
├── id (PK, uuid)
├── conversation_id (FK -> chat_conversations, ON DELETE CASCADE)
├── sender            ENUM('user', 'assistant')
├── content           text
├── citations         jsonb  [{ file_name, page_number, doc_type, snippet }]
├── safety_warning    text (nullable)
├── suggested_action jsonb (nullable) { action, payload }
├── created_at

support_tickets
├── id (PK, uuid)
├── ticket_code       (unique, ví dụ "TK-20261111-001")
├── conversation_id (FK -> chat_conversations, nullable)
├── user_id (FK -> users)
├── product_id (FK -> products, nullable)
├── product_model     (nullable, ví dụ "T2310VBTN")
├── error_code        (nullable, ví dụ "OE")
├── subject           varchar(255)
├── issue_description text
├── mcp_tool_logs     jsonb
├── status            ENUM('open', 'in_progress', 'closed')
├── created_by_ai     boolean
├── created_at, updated_at

ticket_messages
├── id (PK, uuid)
├── ticket_id (FK -> support_tickets)
├── sender            ENUM('admin', 'user')
├── content           text
├── created_at
```

---

## 4. MCP Tools (Input/Output Schema)

### 4.1. `search_user_manuals`
- **Mô tả:** Tìm kiếm ngữ nghĩa trong hướng dẫn sử dụng, quy trình vận hành, cảnh báo an toàn theo model sản phẩm bằng Cosine Distance trên `pgvector(768)`.
- **Cơ chế truy vấn:** Vector hóa truy vấn $\rightarrow$ Tìm kiếm khoảng cách Cosine (`embedding <=> query_vector`) lọc theo `metadata->>'doc_type' IN ('manual', 'user_manual')` và model sản phẩm (nếu có). Ngưỡng tương đồng tối thiểu $\ge 0.65$.
```json
{
  "name": "search_user_manuals",
  "description": "Tìm kiếm ngữ nghĩa trong hướng dẫn sử dụng, quy trình vận hành, cảnh báo an toàn theo model sản phẩm",
  "input_schema": {
    "query": "string",
    "product_model": "string (optional)",
    "doc_type": "enum['manual']",
    "top_k": "int (default 5)"
  },
  "output": [{ "content": "string", "file_name": "string", "page_number": "int", "section_title": "string", "similarity_score": "float" }]
}
```

### 4.2. `lookup_error_code` (Hybrid Search: tsvector + Vector RRF)
- **Mô tả:** Tra cứu nguyên nhân và các bước tự xử lý tại nhà cho một mã lỗi cụ thể bằng thuật toán Hybrid Search kết hợp Full-Text Search (trên cột `fts`) và Vector Cosine Distance.
- **Cơ chế truy vấn & Hợp nhất:**
  - Nhánh 1 (Full-Text Search): Khớp chuỗi chính xác mã lỗi trên cột `document_chunks.fts` (PostgreSQL `tsvector` + GIN Index) và ưu tiên tiêu đề chứa "mã lỗi" / "troubleshooting" $\rightarrow$ Top 10.
  - Nhánh 2 (Vector Search): Embed chuỗi `error_code + symptom_description` tìm kiếm ngữ nghĩa $\rightarrow$ Top 10.
  - Reciprocal Rank Fusion (RRF): Hợp nhất theo công thức $RRF\_Score(d) = \frac{1.5}{60 + Rank_{fts}(d)} + \frac{1.0}{60 + Rank_{vec}(d)}$.
  - Bóc tách cấu trúc chẩn đoán (`cause`, `steps`, `safety_notes`, `source`) từ chunk có điểm cao nhất.
```json
{
  "name": "lookup_error_code",
  "description": "Tra cứu nguyên nhân và các bước tự xử lý tại nhà cho một mã lỗi cụ thể",
  "input_schema": {
    "error_code": "string (ví dụ 'E10', 'OE', 'LE')",
    "product_model": "string (optional)",
    "symptom_description": "string (optional, nếu khách không biết mã lỗi)"
  },
  "output": { "cause": "string", "steps": "string[]", "safety_notes": "string[]", "source": { "file_name": "string", "page_number": "int" } }
}
```

### 4.3. `check_warranty_policy`
- **Mô tả:** Tra cứu chính sách đổi trả, điều kiện và thời hạn bảo hành qua vector search trên các tài liệu `warranty_policy`.
- **Cơ chế truy vấn:** Vector hóa truy vấn, hỗ trợ chính sách bảo hành phân cấp (áp dụng chung toàn hãng hoặc theo model): `(metadata->>'product_model' = :product_model OR metadata->>'product_model' IS NULL)` và `metadata->>'doc_type' IN ('warranty_policy', 'policy')`.
```json
{
  "name": "check_warranty_policy",
  "description": "Tra cứu chính sách đổi trả, điều kiện và thời hạn bảo hành",
  "input_schema": { "product_model": "string", "query": "string" },
  "output": [{ "content": "string", "file_name": "string", "page_number": "int" }]
}
```

### 4.4. `create_support_ticket`
```json
{
  "name": "create_support_ticket",
  "description": "Khởi tạo phiếu yêu cầu kỹ thuật viên khi khách đã thử các bước nhưng không khắc phục được lỗi. CHỈ gọi sau khi khách hàng (role 'user') đã bấm xác nhận trên UI.",
  "input_schema": {
    "conversation_id": "string",
    "product_model": "string",
    "error_code": "string (optional)",
    "issue_description": "string",
    "steps_already_tried": "string"
  },
  "output": { "ticket_id": "string", "status": "'open'" }
}
```

---

## 5. Tech Stack xác nhận cuối

| Layer | Công nghệ | Ghi chú |
| :--- | :--- | :--- |
| Frontend | React 18 + TypeScript + Vite + Tailwind CSS, React Query (data fetching/polling), Zustand (state: auth, chat session) | Giữ nguyên Phase 1 |
| Backend | NestJS + TypeScript, TypeORM + PostgreSQL, Swagger, JWT (`@nestjs/jwt` + `passport-jwt`), `pdf-parse`/`mammoth` | Giữ nguyên TypeORM, chuẩn hóa Auth & Products CRUD |
| AI Service | Python 3.11 + FastAPI, LangGraph, LangChain, MCP SDK (`mcp`) | Giữ nguyên |
| LLM/Embedding Provider | **Factory Pattern** — interface chung `BaseLLMProvider` / `BaseEmbeddingProvider`, 2 implementation: `ShopaikeyProvider` (OpenAI-compatible) và `OllamaProvider` (local) | Chọn qua `.env`: `LLM_PROVIDER=shopaikey|ollama`, `EMBEDDING_PROVIDER=shopaikey|ollama` |
| Database | PostgreSQL 16 + pgvector (1 container) | |
| Async Ingestion | Node.js async/await trong NestJS, không Redis/BullMQ | |
| DevOps | Docker Compose (4 container: frontend, backend, ai-service, postgres), GitLab CI/CD (lint, test, AI MR Review) | |

---

## 6. API Contracts giữa các Service (Đã chuẩn hóa tiền tố `/api/v1`)

### 6.1. Backend ↔ AI Service (Internal REST & SSE)

```
POST /api/v1/ingest/trigger
  body: { document_id, total_chunks, metadata: { product_model, category, doc_type, file_name } }
  response: HTTP 202 Accepted { status: "accepted", message: "Ingestion job started in background", document_id, stream_url }

GET /api/v1/ingest/stream/:document_id        (SSE Stream từ AI Service)
  response (SSE events):
    event: started            data: { document_id, total_chunks, status: "processing", progress: 20 }
    event: progress           data: { document_id, processed_chunks, total_chunks, current_batch, total_batches, progress }
    event: completed          data: { document_id, total_indexed, status: "completed", progress: 100 }
    event: error              data: { document_id, status: "failed", error: string, progress: 0 }

POST /api/v1/chat/stream        (SSE từ AI Service)
  body: { conversation_id, history: [<=9 messages {role, content}], query }
  response (SSE events):
    event: token              data: { content: string }
    event: citation           data: { citations: [{ file_name, page_number, doc_type, section_title, snippet }] }
    event: safety_warning     data: { safety_warning: string }
    event: suggested_action   data: { action: "create_ticket", payload: {...} }
    event: done               data: { status: "completed" }
    event: error              data: { message: string }
```

### 6.2. Frontend ↔ Backend (`http://localhost:3000/api/v1`)

1. **Auth (`snake_case` payload theo `frontend/AUTH.md`)**:
   - `POST /api/v1/auth/register`:
     - Request: `{ "full_name": string, "email": string, "password": string }`
     - Response: HTTP `201` (hoặc `409 Conflict` nếu trùng email)
   - `POST /api/v1/auth/login`:
     - Request: `{ "email": string, "password": string }`
     - Response: `{ "access_token": string, "token_type": "bearer", "user": { "id": string, "email": string, "full_name": string, "role": "admin" | "user" } }`

2. **Products (`camelCase` payload theo `frontend/src/types/product.ts`)**:
   - `GET    /api/v1/products`             (user & admin: `{ data: Product[], total: number }`)
   - `GET    /api/v1/products/:id`         (user & admin: `Product`)
   - `POST   /api/v1/products`             (admin only: thêm sản phẩm, trả `403` nếu là `user`)
   - `PATCH  /api/v1/products/:id`         (admin only: sửa sản phẩm, trả `403` nếu là `user`)
   - `DELETE /api/v1/products/:id`         (admin only: xóa sản phẩm, trả `403` nếu là `user`)

3. **Documents (Admin)**:
   - `POST   /api/v1/documents/upload`             (admin, multipart/form-data: bóc tách chunk-first, lưu DB thô -> 202 Accepted)
   - `GET    /api/v1/documents/:id/status`         (admin, polling progress)
   - `GET    /api/v1/documents/:id/progress-stream` (admin, SSE stream tiến độ embedding real-time)
   - `GET    /api/v1/documents`                    (admin, list + filter theo product/status)
   - `DELETE /api/v1/documents/:id`                (admin, **MỚI**: cascade xóa sạch `document_chunks` tránh vector mồ côi + `fs.promises.unlink` xóa file an toàn)
   - `GET    /api/v1/documents/:id/download`       (user/admin, **BACKLOG**: tải/xem PDF gốc theo trang trích dẫn)

4. **Conversations & Chat (User tại `/chat` & Admin tại `/admin/chat`)**:
   - `GET    /api/v1/conversations`                (lấy danh sách phiên hội thoại của user ORDER BY updated_at DESC)
   - `POST   /api/v1/conversations`                (tạo phiên hội thoại mới: `{ title?: string, product_id?: string }`)
   - `GET    /api/v1/conversations/:id/messages`   (lấy lịch sử tin nhắn của phiên chat ORDER BY created_at ASC, kiểm tra sở hữu 403, trả về citations, safety_warning, suggested_action)
   - `PATCH  /api/v1/conversations/:id`            (đổi tên tiêu đề hội thoại: `{ title: string }`)
   - `DELETE /api/v1/conversations/:id`            (xóa phiên hội thoại, cascade xóa chat_messages)
   - `POST   /api/v1/chat/stream`                  (Stream chat SSE: nhận `{ conversation_id?: string | null, message: string }`; tự tạo conversation_meta nếu thiếu; lưu user message trước; query tối đa 9 history msgs; gọi FastAPI; proxy 5 event chuẩn: token, citation, safety_warning, suggested_action; async persist assistant message sau khi nhận done từ AI; phát done thành công xuống Frontend)

5. **Support Tickets**:
   - `POST   /api/v1/tickets/confirm`      (**user only**: khách xác nhận tạo ticket từ Card UI dưới tin nhắn AI khi nhận `suggested_action`)
   - `GET    /api/v1/tickets`              (admin: tất cả tickets; user: chỉ tickets của mình)
   - `GET    /api/v1/tickets/:id`          (chi tiết ticket kèm thread messages)
   - `PATCH  /api/v1/tickets/:id/status`   (admin only: đổi trạng thái `open` | `in_progress` | `closed`)
   - `POST   /api/v1/tickets/:id/messages` (thread reply: cả admin & user chủ sở hữu ticket)
   - `GET    /api/v1/tickets/:id/messages` (polling cho user/admin xem reply mới)

---

## 7. Hạn chế đã biết (ghi nhận cho TV5 đánh giá & mục "Hạn chế và hướng phát triển")

- **Safety Warning dựa hoàn toàn vào Prompt**: không có node hậu kiểm bắt buộc, nên có rủi ro LLM bỏ sót cảnh báo an toàn trong một số câu trả lời. Cần đo tỷ lệ này trong bộ Ground Truth.
- **Nhận diện Product Model qua NLU**: có thể nhận sai khi tên model gần giống nhau (ví dụ "X200" vs "X200 Pro"). Cần có test case riêng trong bộ 30-50 câu hỏi kiểm thử.
- **Async ingestion không có retry tự động**: nếu lỗi giữa quá trình xử lý (ví dụ network timeout khi gọi `ai-service`), Admin phải tự upload lại file.
- **Dimension embedding cố định 768**: đổi provider giữa kỳ cần re-embed toàn bộ dữ liệu.

---

## 8. Việc cần làm tiếp theo

1. TV2: Đảm bảo Auth module trả đúng `snake_case` (`access_token`, `token_type: 'bearer'`, `user.full_name`), Products module hỗ trợ đủ `GET`, `POST`, `PATCH`, `DELETE /api/v1/products` với `@Roles('admin')`.
2. TV1: Khởi tạo cấu trúc `app/services/llm/` và `app/services/embedding/` theo Factory Pattern, implement `/api/v1/ingest`, `/api/v1/chat/stream` và 4 MCP Tools.
3. TV3: Đổi `VITE_MOCK_AUTH=false` trong `frontend/.env`, hoàn thiện CRUD UI tại `AdminProducts.tsx`, luồng xác nhận tạo Ticket (`suggested_action`), trang Ticket thread riêng và Admin Dashboard Upload + Progress Bar.
4. TV4/TV5: Cập nhật Sơ đồ Use Case, xuất lại ảnh ERD 8 bảng rõ chữ và đồng bộ Sheet RTM theo đúng tài liệu này.