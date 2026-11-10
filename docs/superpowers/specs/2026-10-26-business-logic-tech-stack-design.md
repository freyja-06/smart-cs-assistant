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

### Flow A — Admin quản lý thiết bị & nạp tài liệu kỹ thuật (Products CRUD & Ingestion)

1. Admin đăng nhập → vào Admin Dashboard:
   - Tại `/admin/products`: Admin xem danh sách, thêm mới (`POST /api/v1/products`), cập nhật (`PATCH /api/v1/products/:id`) hoặc xóa thiết bị (`DELETE /api/v1/products/:id`).
   - Tại `/admin/documents`: Admin chọn Product (model máy) → kéo-thả upload file PDF/DOCX (Manual hoặc Policy) qua `POST /api/v1/documents/upload`.
2. NestJS lưu file vào disk/volume, tạo record `knowledge_documents` với `status = 'pending'`, trả response ngay (202 Accepted) để không treo UI.
3. Background async task (trong cùng NestJS process, không cần Redis):
   - Đọc file bằng `pdf-parse` (PDF) / `mammoth` (DOCX).
   - Chunking theo cấu trúc tiêu đề: *Thông số kỹ thuật, Hướng dẫn lắp đặt, Bảng mã lỗi & Cách khắc phục, Cảnh báo an toàn, Điều khoản bảo hành*.
   - Gắn metadata mỗi chunk: `product_model`, `category`, `doc_type`, `page_number`, `file_name`, `section_title`.
   - Gọi Internal REST API của `ai-service`: `POST /api/v1/ingest` theo batch.
4. AI Service tạo embedding (qua Factory: `shopaikey` hoặc `ollama`) → lưu vào `document_chunks` (pgvector).
5. NestJS cập nhật `knowledge_documents.status` (`processing` → `completed`/`failed`) và `progress` (0-100%).
6. Frontend polling `GET /api/v1/documents/:id/status` để hiển thị Indexing Progress Bar.

```mermaid
flowchart TD
    A([Admin đăng nhập]) --> B[Admin Dashboard]
    B --> C[Chọn Product Model]
    C --> D[Upload PDF / DOCX<br/>Manual hoặc Policy]

    D --> E[Frontend gửi request<br/>POST /api/v1/documents/upload]
    E --> F[Lưu file vào Disk / Volume]
    F --> G[(PostgreSQL<br/>knowledge_documents)]
    G --> H["status = pending<br/>progress = 0%"]

    H --> I[Trả HTTP 202 Accepted]
    I --> J[Frontend hiển thị<br/>Indexing Progress Bar]

    H -. Khởi chạy tác vụ nền .-> K["Background Task<br/>Cùng NestJS Process"]
    K --> L{Định dạng file?}
    L -->|PDF| M[pdf-parse]
    L -->|DOCX| N[mammoth]

    M --> O[Trích xuất nội dung]
    N --> O
    O --> P[Chunking theo cấu trúc<br/>tiêu đề và nội dung]
    P --> Q[Gắn metadata cho từng chunk<br/>product_model, category, doc_type<br/>page_number, file_name, section_title]

    Q --> R["Cập nhật status = processing"]
    R --> S[Chia chunks thành batches]
    S --> T["POST /api/v1/ingest<br/>AI Service (Internal REST)"]

    T --> U[Embedding Factory]
    U --> V{Embedding Provider}
    V -->|ShopAIKey| W[Embedding API]
    V -->|Ollama| X[Local Embedding Model]

    W --> Y[(PostgreSQL + pgvector<br/>document_chunks)]
    X --> Y

    Y --> Z{Còn batch?}
    Z -->|Có| S
    Z -->|Không| AA["NestJS cập nhật<br/>status = completed<br/>progress = 100%"]

    T -. Lỗi xử lý .-> AB["status = failed<br/>Lưu thông tin lỗi"]

    K -. Lỗi đọc / chunking .-> AB

    J --> AC["Polling GET<br/>/api/v1/documents/:id/status"]
    AC --> AD[(Đọc trạng thái<br/>và progress từ DB)]
    AD --> AE[Frontend cập nhật Progress Bar]
    AE --> AF{Trạng thái cuối?}
    AF -->|pending / processing| AC
    AF -->|completed| AG([Hiển thị thành công])
    AF -->|failed| AH([Hiển thị lỗi])

    classDef frontend fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef backend fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef storage fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef ai fill:#f3e8ff,stroke:#9333ea,color:#581c87
    classDef error fill:#fee2e2,stroke:#dc2626,color:#991b1b

    class A,B,C,D,J,AC,AE,AG,AH frontend
    class E,F,K,L,M,N,O,P,Q,R,S,AA backend
    class G,H,AD,Y storage
    class T,U,V,W,X ai
    class AB error
```

### Flow B — Khách hàng (hoặc Admin kiểm thử) chat & chẩn đoán lỗi (Chat & Diagnosis)

1. Người dùng đăng nhập (JWT):
   - **Customer (`user`)** vào `/chat` (hoặc xem thiết bị tại `/products`).
   - **Admin (`admin`)** vào `/admin/chat` để kiểm thử chất lượng RAG ngay trên giao diện quản trị.
2. Khi gửi câu hỏi (ví dụ: *"Máy giặt Inverter của tôi báo lỗi E10 và không xả nước"*), NestJS tạo/tiếp tục `chat_conversations` (gắn với `user_id` của người đang đăng nhập), gọi `ai-service` `POST /api/v1/chat/stream` (SSE), forward token-by-token về Frontend.
3. AI Service (LangGraph Agent — 1 node ReAct/Tool-calling):
   - Tự nhận diện `product_model` qua NLU trong câu hỏi hoặc lịch sử hội thoại.
   - Gọi các MCP tools phù hợp: `search_user_manuals`, `lookup_error_code` (hybrid search), `check_warranty_policy`.
   - Tổng hợp context, sinh câu trả lời kèm Citation (file + số trang) và Safety Warning (qua system prompt).
4. Nếu không tìm thấy thông tin liên quan (similarity thấp dưới ngưỡng) → AI từ chối trả lời rõ ràng ("Thông tin này không có trong tài liệu kỹ thuật hiện có") + gợi ý tạo phiếu hỗ trợ.
5. **Xác nhận tạo phiếu hỗ trợ (Chỉ áp dụng cho Customer `user`)**:
   - Nếu khách xác nhận đã thử các bước mà vẫn lỗi → Agent trả về `suggested_action: "create_ticket"` kèm payload đã chuẩn bị (không tự gọi `create_support_ticket` ngay).
   - Frontend hiển thị nút xác nhận cho Customer → khi khách bấm, Frontend gọi `POST /api/v1/tickets/confirm` ở Backend → Backend tạo `support_tickets` (gọi MCP tool `create_support_ticket` hoặc service nội bộ).
6. Khi SSE stream kết thúc (`event: done`), NestJS lưu `chat_messages` (nội dung, citations, safety_warning, sender) vào DB.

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
├── product_id (FK -> products, nullable — AI tự nhận diện trong lúc chat)
├── status            ENUM('active', 'closed')
├── created_at, updated_at

chat_messages
├── id (PK, uuid)
├── conversation_id (FK -> chat_conversations)
├── sender            ENUM('user', 'assistant')
├── content           text
├── citations         jsonb  [{ file_name, page_number, doc_type, snippet }]
├── safety_warning    text (nullable)
├── created_at

support_tickets
├── id (PK, uuid)
├── conversation_id (FK -> chat_conversations, nullable)
├── user_id (FK -> users)
├── product_id (FK -> products)
├── error_code        (nullable, ví dụ "E10")
├── issue_description text
├── steps_already_tried text (nullable)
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

POST /api/v1/chat/stream        (SSE)
  body: { conversation_id, message, history: [...] }
  response (SSE events):
    event: token              data: { content: string }
    event: citation           data: { file_name, page_number, doc_type }
    event: suggested_action   data: { action: "create_ticket", payload: {...} }
    event: done               data: { full_response, safety_warning }
    event: error              data: { message }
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
   - `POST   /api/v1/conversations`                (tạo phiên hội thoại mới)
   - `GET    /api/v1/conversations/:id/messages`   (lấy lịch sử tin nhắn của phiên chat, kiểm tra sở hữu 403)
   - `PATCH  /api/v1/conversations/:id`            (đổi tên tiêu đề hội thoại)
   - `DELETE /api/v1/conversations/:id`            (xóa phiên hội thoại, cascade xóa chat_messages)
   - `POST   /api/v1/chat/stream`                  (forward SSE từ AI Service: tự tạo conversation_meta, truyền 8-10 msgs history, zero-buffering X-Accel-Buffering: no, 5 event chuẩn: token, citation, safety_warning, suggested_action, done)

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