# Thiết kế chi tiết Business Logic & Tech Stack – Smart CS Assistant

*Tài liệu bổ sung và cụ thể hoá cho `phân công.md`, chốt các quyết định kỹ thuật và nghiệp vụ còn mơ hồ sau buổi brainstorming ngày 2026-10-26.*

---

## 0. Bối cảnh

Phase 1 skeleton đã có sẵn:
- NestJS backend với CRUD Products cơ bản (TypeORM, `product.entity.ts`).
- React + Vite + Tailwind frontend với trang `ProductList.tsx`.
- FastAPI AI Service chỉ có health check.
- PostgreSQL + pgvector, Docker Compose 4 container.

Tài liệu này mở rộng toàn bộ business logic (Auth, Ingestion, Chat/RAG, Ticket) và chốt các lựa chọn công nghệ còn để mở trong `phân công.md`.

---

## 1. Các quyết định chốt (Decision Log)

| Hạng mục | Quyết định | Lý do / Trade-off |
| :--- | :--- | :--- |
| Vector DB | **pgvector**, gộp vào 1 container Postgres duy nhất | Giảm số container, đủ hiệu năng cho quy mô 15-25 tài liệu demo |
| Embedding & LLM Provider | **Factory Pattern**, chuyển đổi linh hoạt giữa `shopaikey` (OpenAI-compatible) và **Ollama local** qua `.env` | Không phụ thuộc cứng 1 nhà cung cấp, dễ demo offline khi cần |
| Auth | JWT, 2 role: `admin`, `user` (customer) | Cần đăng nhập để lưu lịch sử chat & gắn Ticket đúng chủ |
| Lưu mã lỗi kỹ thuật | **Không tách bảng riêng**; tra cứu bằng **Hybrid Search** (keyword/structured match + vector semantic) trên `document_chunks` | Cách trình bày mã lỗi trong Manual đa dạng, không theo khuôn cố định; hybrid giảm rủi ro miss cả 2 chiều |
| Schema vector chunks | **1 bảng chung** `document_chunks` (metadata JSONB) cho cả Manual & Policy | Đơn giản, dễ mở rộng thêm loại tài liệu mới sau này |
| Xử lý câu hỏi ngoài phạm vi | AI **từ chối trả lời rõ ràng** + gợi ý tạo Ticket | Chống ảo giác (hallucination), đúng yêu cầu Faithfulness của đề bài |
| Xử lý bất đồng bộ ingestion | **Async đơn giản** (không Redis/BullMQ), dùng cột `status`/`progress` + polling | Đủ cho quy mô bài tập lớn (15-25 file); tiết kiệm thời gian dev cho RAG/MCP |
| Thiết kế LangGraph Agent | **1 Agent node** (ReAct / Tool-calling) duy nhất bind tất cả MCP tools, có node hậu kiểm riêng cho một số bước | Linh hoạt hơn routing cứng, giảm số lượt gọi LLM |
| Safety Warning (cảnh báo an toàn) | Dựa hoàn toàn vào **System Prompt**, không có node hậu kiểm bắt buộc chèn | Đơn giản hoá; rủi ro LLM bỏ qua được ghi nhận vào mục Hạn chế (TV5 đánh giá định lượng) |
| Nhận diện Product Model | AI **tự nhận diện qua NLU** trong câu hỏi/lịch sử hội thoại, không cần dropdown chọn thủ công | UX mượt hơn; rủi ro nhận sai model tên gần giống được ghi nhận vào mục Hạn chế |
| Trigger tạo Support Ticket | Agent **gợi ý** hành động, nhưng phải có **xác nhận của khách trên UI** mới thực sự tạo Ticket | Tránh AI tạo ticket nhầm khi khách chỉ đang hỏi thêm |
| Luồng xử lý Ticket | Đơn giản: lưu DB, Admin xem & đổi status thủ công (`open → in_progress → closed`), không gán Agent, không notify tự động | Đủ minh chứng giá trị nghiệp vụ mà không kéo dài thời gian dev ngoài trọng tâm AI/RAG |
| Vị trí Admin reply Ticket | **Thread riêng trên từng Ticket**, tách biệt với cuộc hội thoại chat AI gốc | Rõ ràng về mặt nghiệp vụ: AI tư vấn kỹ thuật, Admin xử lý case leo thang |
| Nhận tin Admin reply | **Polling đơn giản** (gọi API định kỳ), không dùng WebSocket/SSE riêng | Giảm độ phức tạp hạ tầng, đủ cho quy mô demo |
| ORM Backend | **Giữ nguyên TypeORM** (đã dùng từ Phase 1) | Không tốn công refactor entity hiện có, nhất quán decorator-style với NestJS |

---

## 2. Luồng nghiệp vụ cốt lõi (Core Business Flows)

### Flow A — Admin nạp tài liệu kỹ thuật (Ingestion)

1. Admin đăng nhập → vào Admin Dashboard → chọn Product (model máy) → kéo-thả upload file PDF/DOCX (Manual hoặc Policy).
2. NestJS lưu file vào disk/volume, tạo record `knowledge_documents` với `status = 'pending'`, trả response ngay (202 Accepted) để không treo UI.
3. Background async task (trong cùng NestJS process, không cần Redis):
   - Đọc file bằng `pdf-parse` (PDF) / `mammoth` (DOCX).
   - Chunking theo cấu trúc tiêu đề: *Thông số kỹ thuật, Hướng dẫn lắp đặt, Bảng mã lỗi & Cách khắc phục, Cảnh báo an toàn, Điều khoản bảo hành*.
   - Gắn metadata mỗi chunk: `product_model`, `category`, `doc_type`, `page_number`, `file_name`, `section_title`.
   - Gọi `ai-service` endpoint `POST /api/v1/ingest` theo batch.
4. AI Service tạo embedding (qua Factory: `shopaikey` hoặc `ollama`) → lưu vào `document_chunks` (pgvector).
5. NestJS cập nhật `knowledge_documents.status` (`processing` → `completed`/`failed`) và `progress` (0-100%).
6. Frontend polling `GET /documents/:id/status` để hiển thị Indexing Progress Bar.


```mermaid

flowchart TD
    A([Admin đăng nhập]) --> B[Admin Dashboard]
    B --> C[Chọn Product Model]
    C --> D[Upload PDF / DOCX<br/>Manual hoặc Policy]

    D --> E[Frontend gửi request<br/>NestJS Backend]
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
    S --> T["POST /api/v1/ingest<br/>AI Service"]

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

    J --> AC["Polling GET<br/>/documents/:id/status"]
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
### Flow B — Khách hàng chat & chẩn đoán lỗi (Chat & Diagnosis)

1. User đăng nhập (JWT) → vào Chat Portal → gửi câu hỏi (ví dụ: *"Máy giặt Inverter của tôi báo lỗi E10 và không xả nước"*).
2. NestJS tạo/tiếp tục `chat_conversations`, gọi `ai-service` `POST /api/v1/chat/stream` (SSE), forward token-by-token về Frontend.
3. AI Service (LangGraph Agent — 1 node ReAct/Tool-calling):
   - Tự nhận diện `product_model` qua NLU trong câu hỏi hoặc lịch sử hội thoại.
   - Gọi các MCP tools phù hợp: `search_user_manuals`, `lookup_error_code` (hybrid search), `check_warranty_policy`.
   - Tổng hợp context, sinh câu trả lời kèm Citation (file + số trang) và Safety Warning (qua system prompt).
4. Nếu không tìm thấy thông tin liên quan (similarity thấp dưới ngưỡng) → AI từ chối trả lời rõ ràng ("Thông tin này không có trong tài liệu kỹ thuật hiện có") + gợi ý nút "Tạo phiếu hỗ trợ".
5. Nếu khách xác nhận đã thử các bước mà vẫn lỗi → Agent trả về `suggested_action: "create_ticket"` kèm payload đã chuẩn bị (không tự gọi `create_support_ticket` ngay) → Frontend hiển thị nút xác nhận → khi khách bấm, Frontend gọi `POST /tickets/confirm` ở Backend → Backend tạo `support_tickets` (có thể gọi lại MCP tool hoặc tạo trực tiếp, không cần LLM suy luận thêm ở bước này).
6. Khi SSE stream kết thúc (`event: done`), NestJS lưu `chat_messages` (nội dung, citations, safety_warning, sender) vào DB.

### Flow C — Admin xử lý Support Ticket

1. Admin vào Dashboard Tickets → xem danh sách (kèm: mã lỗi, model máy, các bước AI đã gợi ý, log MCP tool call dẫn tới ticket đó).
2. Admin đổi `status` thủ công (`open` → `in_progress` → `closed`).
3. Admin gửi reply trong **thread riêng của Ticket** (`ticket_messages`), không gộp vào chat AI gốc.
4. Customer vào trang "Ticket của tôi" → polling `GET /tickets/:id/messages` để thấy reply mới từ Admin.

---

## 3. Data Model (ERD)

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
├── category          ENUM('washing_machine', 'air_conditioner', 'fryer', 'network_device')  (thêm category mới qua enum ProductCategory)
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
├── user_id (FK -> users)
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
├── steps_already_tried text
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

**Ghi chú thiết kế:**
- `document_chunks.metadata` dùng JSONB để filter kết hợp (`WHERE metadata->>'product_model' = ...`) với `embedding <=> query_vector` — nền tảng cho Hybrid Search của `lookup_error_code`.
- `support_tickets.error_code` được trích xuất bởi Agent (LLM extract) lúc tạo ticket, không có bảng mã lỗi chuẩn hoá riêng.
- `support_tickets.conversation_id` là nullable (cho phép tạo ticket không gắn với chat conversation).
- `knowledge_documents` và `document_chunks` tách rời để re-index không ảnh hưởng metadata quản lý file ở Backend; `document_chunks.document_id` có `ON DELETE CASCADE`.
- Cột `document_chunks.embedding vector(768)` là NOT NULL.
- Thêm category mới thông qua enum `ProductCategory` trong backend code.

---

## 4. MCP Tools (Input/Output Schema)

### 4.1. `search_user_manuals`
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
Thực hiện: vector similarity search trên `document_chunks`, filter `metadata.doc_type='manual'` (+ `product_model` nếu có).

### 4.2. `lookup_error_code` (Hybrid Search)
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
Thực hiện (Hybrid):
1. Keyword/exact-match: tìm chunk chứa đúng `error_code` trong `content` hoặc `metadata.section_title` chứa "Error Code"/"Mã lỗi".
2. Vector search: `query = error_code + symptom_description`.
3. Merge & re-rank (exact match ưu tiên trọng số cao hơn similarity thuần).

Lý do cần Hybrid: cách trình bày mã lỗi trong Manual đa dạng (bảng, văn bản mô tả triệu chứng rải rác) — semantic-only có thể miss khi câu hỏi không chứa từ khóa đúng, keyword-only có thể miss khi khách diễn đạt khác đi.

### 4.3. `check_warranty_policy`
```json
{
  "name": "check_warranty_policy",
  "description": "Tra cứu chính sách đổi trả, điều kiện và thời hạn bảo hành",
  "input_schema": { "product_model": "string", "query": "string" },
  "output": [{ "content": "string", "file_name": "string", "page_number": "int" }]
}
```
Thực hiện: vector search trên `document_chunks`, filter `metadata.doc_type='warranty_policy'`.

### 4.4. `create_support_ticket`
```json
{
  "name": "create_support_ticket",
  "description": "Khởi tạo phiếu yêu cầu kỹ thuật viên khi khách đã thử các bước nhưng không khắc phục được lỗi. CHỈ gọi sau khi khách đã bấm xác nhận trên UI.",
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
Flow xác nhận: Agent **không gọi trực tiếp** tool này trong vòng suy luận. Agent trả về `suggested_action: "create_ticket"` kèm payload chuẩn bị sẵn → Frontend render nút xác nhận → khi khách bấm, Frontend gọi `POST /tickets/confirm` ở Backend → Backend thực hiện tạo Ticket (gọi lại MCP tool hoặc tạo trực tiếp qua service nội bộ, không cần LLM suy luận thêm ở bước này).

---

## 5. Tech Stack xác nhận cuối

| Layer | Công nghệ | Ghi chú |
| :--- | :--- | :--- |
| Frontend | React 18 + TypeScript + Vite + Tailwind CSS, React Query (data fetching/polling), Zustand (state: auth, chat session) | Giữ nguyên Phase 1 |
| Backend | NestJS + TypeScript, TypeORM + PostgreSQL, Swagger, JWT (`@nestjs/jwt` + `passport-jwt`), `pdf-parse`/`mammoth` | Giữ nguyên TypeORM, thêm Auth module |
| AI Service | Python 3.11 + FastAPI, LangGraph, LangChain, MCP SDK (`mcp`) | Giữ nguyên |
| LLM/Embedding Provider | **Factory Pattern** — interface chung `BaseLLMProvider` / `BaseEmbeddingProvider`, 2 implementation: `ShopaikeyProvider` (OpenAI-compatible) và `OllamaProvider` (local) | Chọn qua `.env`: `LLM_PROVIDER=shopaikey|ollama`, `EMBEDDING_PROVIDER=shopaikey|ollama` |
| Database | PostgreSQL 16 + pgvector (1 container) | |
| Async Ingestion | Node.js async/await trong NestJS, không Redis/BullMQ | |
| DevOps | Docker Compose (4 container: frontend, backend, ai-service, postgres), GitLab CI/CD (lint, test, AI MR Review) | |

### 5.1. Factory Pattern cho LLM & Embedding (`ai-service/app/services/`)

```python
# app/services/llm/base.py
class BaseLLMProvider(ABC):
    @abstractmethod
    async def generate(self, messages: list, tools: list = None) -> LLMResponse: ...

# app/services/llm/shopaikey_provider.py
class ShopaikeyProvider(BaseLLMProvider):
    """OpenAI-compatible client, model ví dụ 'gemini-2.5-flash'"""

# app/services/llm/ollama_provider.py
class OllamaProvider(BaseLLMProvider):
    """Ollama local client, model ví dụ 'llama3.1' / 'qwen2.5'"""

# app/services/llm/factory.py
def get_llm_provider() -> BaseLLMProvider:
    provider = settings.LLM_PROVIDER  # "shopaikey" | "ollama"
    if provider == "shopaikey":
        return ShopaikeyProvider(...)
    elif provider == "ollama":
        return OllamaProvider(...)
    raise ValueError(f"Unknown LLM_PROVIDER: {provider}")
```

Tương tự cho `app/services/embedding/factory.py` với interface `async def embed(texts: list[str]) -> list[list[float]]`.

**Lưu ý quan trọng — chiều vector (dimension):** cột `document_chunks.embedding` cố định `vector(768)`. Nếu đổi `EMBEDDING_PROVIDER`, output dimension phải khớp 768 (ví dụ Ollama `nomic-embed-text` = 768). Nếu provider khác cho ra dimension khác (OpenAI/Gemini có thể là 768 hoặc 1536 tùy model), cần:
- Chọn model embedding có output đúng 768, hoặc
- Thêm bước truncate/projection, hoặc
- Tạo migration đổi cột `vector()` dimension + re-index toàn bộ tài liệu hiện có.

Khuyến nghị: chốt 1 embedding model cho toàn bộ quá trình phát triển và test, tránh đổi provider giữa kỳ vì sẽ cần re-embed lại toàn bộ dữ liệu.

---

## 6. API Contracts giữa các Service

### 6.1. Backend ↔ AI Service

```
POST /api/v1/ingest
  body: { document_id, chunks: [{ content, metadata }] }
  response: { status: "success", chunks_indexed: number }

POST /api/v1/chat/stream        (SSE)
  body: { conversation_id, message, history: [...] }
  response (SSE events):
    event: token              data: { content: string }
    event: citation           data: { file_name, page_number, doc_type }
    event: suggested_action   data: { action: "create_ticket", payload: {...} }
    event: done                data: { full_response, safety_warning }
    event: error                data: { message }
```

### 6.2. Frontend ↔ Backend

```
POST   /auth/login, /auth/register
GET    /products, POST /products                      (admin)
POST   /documents/upload                                (admin, multipart)
GET    /documents/:id/status                            (polling progress)
GET    /documents                                       (admin, list + filter theo product)
POST   /chat/stream                                      (forward SSE từ AI Service)
GET    /conversations/:id/messages
POST   /tickets/confirm                                  (khách xác nhận tạo ticket từ suggested_action)
GET    /tickets                                           (admin: tất cả, user: chỉ của mình)
PATCH  /tickets/:id/status                                (admin)
POST   /tickets/:id/messages                              (thread reply: admin & user)
GET    /tickets/:id/messages                              (polling cho user xem reply mới)
```

---

## 7. Hạn chế đã biết (ghi nhận cho TV5 đánh giá & mục "Hạn chế và hướng phát triển")

- **Safety Warning dựa hoàn toàn vào Prompt**: không có node hậu kiểm bắt buộc, nên có rủi ro LLM bỏ sót cảnh báo an toàn trong một số câu trả lời. Cần đo tỷ lệ này trong bộ Ground Truth.
- **Nhận diện Product Model qua NLU**: có thể nhận sai khi tên model gần giống nhau (ví dụ "X200" vs "X200 Pro"). Cần có test case riêng trong bộ 30-50 câu hỏi kiểm thử.
- **Async ingestion không có retry tự động**: nếu lỗi giữa quá trình xử lý (ví dụ network timeout khi gọi `ai-service`), Admin phải tự upload lại file.
- **Dimension embedding cố định 768**: đổi provider giữa kỳ cần re-embed toàn bộ dữ liệu.

---

## 8. Việc cần làm tiếp theo

1. TV2: Khởi tạo Auth module (JWT, role guard), mở rộng Entity theo ERD ở Mục 3.
2. TV1: Khởi tạo cấu trúc `app/services/llm/` và `app/services/embedding/` theo Factory Pattern ở Mục 5.1, implement 4 MCP Tools ở Mục 4.
3. TV3: Dựng UI luồng xác nhận tạo Ticket (`suggested_action`), trang Ticket thread riêng, Admin Dashboard Upload + Progress Bar.
4. TV4/TV5: Dùng tài liệu này làm căn cứ vẽ Use Case/Sequence Diagram và chuẩn bị Ground Truth dataset bao phủ các case trong Mục 7.
