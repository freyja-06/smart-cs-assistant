# Smart CS Assistant — Luồng từ câu hỏi đến câu trả lời

> Tài liệu dành cho developer/maintainer.
>
> Tài liệu này mô tả luồng runtime của một câu hỏi từ Frontend đến câu trả lời cuối cùng, đồng thời mô tả đầy đủ vòng đời ingestion để giải thích dữ liệu được tạo ra và trở thành nguồn tra cứu như thế nào.
>
> **Cập nhật:** 2026-11-20
>
> **Phạm vi code tham chiếu:** `frontend/`, `backend/`, `ai-service/`, `docker-compose.yml`.

---

## 1. Mục tiêu và cách đọc tài liệu

Thiết kế tách **chuẩn bị dữ liệu**, **tìm bằng chứng**, **diễn giải bằng LLM** và **chốt kết quả gửi cho UI**. Khi câu trả lời sai, cần xác định sai ở tầng nào thay vì chỉ chỉnh prompt.

1. **Backend:** xác thực, kiểm tra ownership, lưu câu hỏi, rồi gửi câu hỏi và history sang AI Service.
2. **AI Service:** preflight có thể trả một câu cố định, không cần LLM hay tool. Nếu đi vào graph, code áp dụng một số guard/prefetch bảo hành; thông thường LLM đọc system prompt + history + câu hiện tại để chọn tool.
3. **MCP và Hybrid Search:** lọc phạm vi tài liệu, tra vector/FTS, xếp hạng chunk. Tool định dạng kết quả; LLM ở lượt kế tiếp đọc `ToolMessage`, không đọc trực tiếp PDF hoặc database.
4. **`respond` và SSE:** code quyết định giữ text LLM, thay bằng câu fallback, hay báo lỗi. Citation có cấu trúc đi riêng từ kết quả tool. Backend chỉ phát `done` cho browser sau khi lưu assistant message thành công.

**Cách đọc khi debug:** xem §2–3 để nắm kiến trúc; §4–19 nếu nghi dữ liệu chưa sẵn sàng; §26–34 để truy từ prompt, tool args và kết quả search tới câu trả lời thật; §35–38 nếu sai ở stream hoặc persistence; §45–48 để khoanh vùng theo triệu chứng.

Có hai luồng lớn cần phân biệt:

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ LUỒNG INGESTION — chuẩn bị dữ liệu tra cứu                               │
│ Admin upload → Parse → Chunk → Lưu chunk thô → Embedding → pgvector/FTS │
└──────────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ LUỒNG CHAT — dùng dữ liệu đã index để trả lời                            │
│ User hỏi → Agent chọn tool → Hybrid Search → Evidence → LLM → SSE       │
└──────────────────────────────────────────────────────────────────────────┘
```

Nếu ingestion chưa hoàn tất, chunk chưa có `embedding` sẽ không được Hybrid Search chọn; đồng thời Hybrid Search chỉ đọc chunk thuộc document có `status = completed`. Vì vậy cần đọc phần ingestion trước khi phân tích các lỗi kiểu “tài liệu đã upload nhưng AI không tìm thấy”.

### 1.1. Nguyên tắc hệ thống

- PostgreSQL là nguồn dữ liệu chính cho conversation, message, document và chunk.
- AI Service không tự đọc lịch sử hội thoại từ Backend; Backend phải truyền `history` trong request.
- Nhánh graph của Agent chỉ được trả lời dựa trên kết quả MCP/tài liệu đã lập chỉ mục; preflight là ngoại lệ cố định cho greeting/out-of-scope/context thiếu.
- Câu hỏi ngoài phạm vi tài liệu phải được từ chối rõ ràng, không được suy đoán như kiến thức chắc chắn.
- Tài liệu của một hãng không được dùng làm chính sách chung cho hãng khác.
- AI chỉ đề xuất tạo Ticket; việc tạo Ticket cần người dùng xác nhận trên UI.
- Ingestion embedding chạy bất đồng bộ, không chặn request upload.
- Dimension embedding hiện cố định là `768`.

---

## 2. Kiến trúc tổng thể

```mermaid
flowchart LR
    U[User/Admin] --> FE[Frontend React + Vite]
    FE --> NG[Nginx Gateway]

    NG --> BE[Backend NestJS]
    NG --> FE

    BE --> DB[(PostgreSQL + pgvector)]
    BE --> AI[AI Service FastAPI]

    AI --> G[LangGraph Agent]
    G --> LLM[LLM Provider]
    G --> MCP[MCP Tool Registry]
    MCP --> HS[Hybrid Search]
    HS --> DB
    HS --> EMB[Embedding Provider]
    AI -->|embed chunk text| EMB

    ADM[Admin upload] --> FE
    BE -->|save raw chunks| DB
    BE -->|trigger with document ID and count| AI
    AI -->|read pending chunks and commit vectors| DB
```

### 2.1. Các service

| Thành phần | Port/container | Trách nhiệm chính |
|---|---:|---|
| Frontend | `5173` | Chat UI, admin upload, citation, safety warning, Ticket confirmation, progress display |
| Nginx Gateway | `8080` host → `80` container | Reverse proxy Frontend/Backend, SSE no-buffering theo cấu hình upstream |
| Backend NestJS | `3000` | JWT, ownership, conversation, document upload, chunking, proxy SSE, persistence |
| AI Service FastAPI | `8000` | Agent, MCP, LLM, embedding, Hybrid Search, ingestion worker |
| PostgreSQL + pgvector | `5432` | Relational data, vector embedding, PostgreSQL full-text search |

### 2.2. Dependency runtime trong Docker Compose

`docker-compose.yml` hiện cấu hình:

- `ai-service` chờ PostgreSQL `service_healthy`; publish Swagger/dev API tại `127.0.0.1:8000`.
- `backend` chờ PostgreSQL `service_healthy` và AI Service đã khởi động (`service_started`, không nhất thiết healthy); publish Swagger/dev API tại `127.0.0.1:3000`.
- `gateway` chờ Frontend đã khởi động và Backend đạt `service_healthy`.
- Backend healthcheck gọi `GET /api/v1/health`; endpoint trả `ok`, không xác minh DB hay AI Service.

URL Swagger khi chạy Compose:

- Backend: `http://127.0.0.1:3000/api/docs`
- AI Service: `http://127.0.0.1:8000/docs`
- Backend qua Gateway: `http://127.0.0.1:8080/api/docs`
- Gateway `/docs` không phải AI Swagger; path này được Frontend xử lý.
- PostgreSQL healthcheck dùng `pg_isready`.

Đây là điều kiện lúc khởi động qua Compose, không bảo vệ liên tục sau khi upstream mất kết nối. Container `running` không đồng nghĩa ứng dụng bên trong đang lắng nghe: với `502 Connection refused`, kiểm tra health và log Backend. Cổng `3000` và `8000` dùng trong mạng container; debug từ host qua `http://127.0.0.1:8080`. Vite ở `:5173` không proxy `/api/v1`, nên mở trực tiếp không tương đương đi qua Gateway.

---

## 3. Các bảng dữ liệu liên quan

```mermaid
erDiagram
    users ||--o{ knowledge_documents : uploads
    products |o--o{ knowledge_documents : scopes
    knowledge_documents ||--o{ document_chunks : contains
    users ||--o{ chat_conversations : owns
    chat_conversations ||--o{ chat_messages : contains
    chat_conversations |o--o{ support_tickets : escalates
    support_tickets ||--o{ ticket_messages : contains

    knowledge_documents {
        uuid id PK
        uuid product_id FK "nullable"
        enum doc_type
        varchar file_name
        varchar file_path
        enum status
        int progress
        uuid uploaded_by FK
        text error_message
    }

    document_chunks {
        uuid id PK
        uuid document_id FK
        int chunk_index
        text content
        vector embedding "vector(768), nullable"
        tsvector fts
        jsonb metadata
    }

    chat_conversations {
        uuid id PK
        uuid user_id FK
        varchar title
        enum status
        timestamp updated_at
    }

    chat_messages {
        uuid id PK
        uuid conversation_id FK
        enum sender
        text content
        jsonb citations
        text safety_warning
        jsonb suggested_action
        jsonb mcp_tool_logs
    }
```

### 3.1. `knowledge_documents`

Đại diện cho tài liệu gốc được upload.

Các trường quan trọng:

- `id`: UUID của tài liệu.
- `file_name`: tên gốc của file.
- `file_path`: đường dẫn vật lý trong container Backend.
- `product_id`: sản phẩm liên kết, có thể `NULL` nếu tài liệu là chính sách chung.
- `doc_type`: loại tài liệu, ví dụ `manual`, `warranty_policy`, `safety`.
- `status`: `pending`, `processing`, `completed`, `failed`.
- `progress`: phần trăm tiến độ.
- `error_message`: lỗi cuối cùng nếu thất bại.
- `uploaded_by`: admin upload tài liệu.

### 3.2. `document_chunks`

Đại diện cho đơn vị nhỏ nhất được Hybrid Search xem xét.

- `content`: nội dung chunk.
- `chunk_index`: thứ tự chunk trong tài liệu.
- `embedding`: vector 768 chiều, có thể `NULL` trong giai đoạn raw chunk.
- `fts`: vector full-text search của PostgreSQL.
- `metadata`: JSONB giữ phạm vi, trang và section.

Metadata chuẩn do Backend tạo:

```json
{
  "product_model": "T2310VBTN",
  "category": "washing_machine",
  "doc_type": "manual",
  "page_number": 19,
  "file_name": "manual-lg.pdf",
  "section_title": "Khắc phục sự cố"
}
```

Tài liệu bảo hành tổng quát có thể không có `product_model`. Khi đó việc giới hạn theo hãng có thể dựa vào `products.manufacturer` hoặc tên file tài liệu.

### 3.3. `chat_conversations` và `chat_messages`

- Conversation thuộc về một user.
- Message thuộc về conversation.
- `chat_messages.sender` là `user` hoặc `assistant`.
- Assistant message lưu thêm `citations`, `safety_warning`, `suggested_action` và `mcp_tool_logs`.
- User message không được lưu từng token; assistant message chỉ được insert khi stream hoàn thành và Backend nhận được event `done` từ AI Service.

### 3.4. Delete rules quan trọng

- Xóa `knowledge_documents` cascade xuống `document_chunks`; API hiện chủ động xóa chunk trước khi xóa document.
- Xóa conversation cascade xuống `chat_messages`, nhưng ticket liên kết với conversation được `SET NULL` chứ không bị xóa.
- Xóa user không luôn cascade: document có thể `RESTRICT` vì giữ người upload; ticket có thể `SET NULL` hoặc bị giới hạn tùy migration/schema hiện hành. Nếu xóa user thất bại, kiểm tra FK thay vì giả định cascade.
- Xóa product có thể `SET NULL` ở document, nhưng ticket tham chiếu product có thể `RESTRICT`.

Khi cần kiểm chứng, đọc entity và DDL hiện tại cùng với tài liệu ERD; ERD cũ có thể thiếu `chunk_index` hoặc không phản ánh index HNSW.

---

# PHẦN A — LUỒNG INGESTION

## 4. Ingestion là gì?

Ingestion là quá trình biến một file PDF/DOCX thành các chunk có embedding và metadata để Hybrid Search có thể tìm được.

```text
File vật lý
  → knowledge_documents
  → parse thành các trang
  → clean text
  → semantic chunking
  → document_chunks với embedding = NULL
  → AI ingest trigger
  → embedding theo batch
  → document_chunks.embedding = vector(768)
  → status = completed
  → Hybrid Search có thể sử dụng
```

Upload thành công không đồng nghĩa tài liệu đã sẵn sàng tra cứu. Upload chỉ tạo record tài liệu và kích hoạt xử lý nền. Chỉ các chunk có `embedding IS NOT NULL` mới đi vào truy vấn Hybrid Search.

---

## 5. Bước 1 — Admin upload tài liệu

### 5.1. Endpoint

```http
POST /api/v1/documents/upload
Authorization: Bearer <JWT>
Content-Type: multipart/form-data
```

Form fields:

- `file`: file PDF hoặc DOCX.
- `docType`: loại tài liệu.
- `productId`: tùy chọn, UUID của product.

Endpoint được bảo vệ bởi:

- `JwtAuthGuard` — request phải có JWT hợp lệ.
- `RolesGuard` — chỉ role `admin` được upload.
- `FileInterceptor` — nhận multipart và lưu file.
- `documentFileFilter` — lọc phần mở rộng/loại file.
- Giới hạn file: `50 MiB`.

File tham chiếu:

- `backend/src/modules/documents/documents.controller.ts`
- `backend/src/modules/documents/documents.multer.ts`
- `backend/src/modules/documents/dto/upload-document.dto.ts`

### 5.2. Validation và tạo record

`DocumentsService.upload()` thực hiện:

1. Nếu có `productId`, tìm product tương ứng.
2. Nếu product không tồn tại, trả lỗi `400`.
3. Tạo `KnowledgeDocument` với:
   - `fileName = file.originalname`
   - `filePath = file.path`
   - `status = pending`
   - `progress = 0`
   - `uploadedById = user.id`
   - `productId`
   - `docType`
4. Lưu record vào PostgreSQL.
5. Gọi `processDocumentAsync(saved.id)` theo kiểu fire-and-forget.
6. Trả response `202 Accepted` ngay.

`202 Accepted` có nghĩa là request đã được nhận và công việc được xếp vào xử lý nền; không có nghĩa embedding đã hoàn tất.

Nếu upload hoặc tạo record thất bại sau khi file đã được ghi, service cố gắng `unlink` file vật lý để tránh file mồ côi.

### 5.3. Sơ đồ upload

```mermaid
sequenceDiagram
    actor Admin
    participant FE as Frontend Admin
    participant NG as Nginx
    participant BE as DocumentsController
    participant DB as PostgreSQL
    participant FS as File System
    participant Worker as processDocumentAsync

    Admin->>FE: Chọn PDF/DOCX + docType + product tùy chọn
    FE->>NG: POST /api/v1/documents/upload
    NG->>BE: Forward multipart + JWT
    BE->>BE: JWT + role admin
    BE->>FS: Multer filter extension và MIME khớp, lưu file
    BE->>BE: Validate DTO
    BE->>DB: Kiểm tra product nếu có
    BE->>DB: INSERT knowledge_documents(status=pending, progress=0)
    BE->>BE: FileCleanupInterceptor dọn file nếu handler/validation lỗi
    BE-->>FE: 202 Accepted + document metadata
    BE->>Worker: Chạy xử lý bất đồng bộ
```

---

## 6. Bước 2 — Khởi động xử lý và trạng thái ban đầu

`processDocumentAsync(id)` tải lại document từ database.

Nếu document không tồn tại, service ghi log và dừng.

Nếu tồn tại:

1. Tìm product nếu `productId` có giá trị.
2. Cập nhật:
   - `status = processing`
   - `progress = 10`
3. Lưu lại database.
4. Parse file.
5. Chunk nội dung.
6. Lưu raw chunks.
7. Cập nhật `progress = 20`.
8. Gọi AI Service để nhúng vector.
9. Theo dõi progress SSE.

### 6.1. Ý nghĩa progress

| Progress | Ý nghĩa thực tế |
|---:|---|
| `0` | Record mới được tạo, chưa bắt đầu parse |
| `10` | Backend đã bắt đầu xử lý cấu trúc tài liệu |
| `20` | Parse/chunk hoàn tất và raw chunks đã được lưu |
| `21..99` | AI Service đang embedding theo batch |
| `100` | Worker/Backend đã phát hoặc ghi completed; cần xác nhận `total_chunks > 0` và `missing_embeddings = 0` để kết luận readiness |

Progress không phải là số token đã xử lý. Nó là chỉ báo cấp tài liệu.

---

## 7. Bước 3 — Parse PDF/DOCX

File: `backend/src/modules/documents/document-parser.service.ts`.

### 7.1. Làm sạch text

`cleanText()` thực hiện:

1. Xóa ký tự NUL `\u0000` để tránh lỗi PostgreSQL UTF-8.
2. Chuẩn hóa line ending về `\n`.
3. Gom nhiều space/tab/non-breaking space thành một space.
4. Trim từng dòng.
5. Gom từ 3 newline liên tiếp trở lên thành 2 newline.
6. Trim toàn bộ văn bản.

Mục tiêu là giữ paragraph break nhưng loại bỏ nhiễu layout cơ bản.

### 7.2. PDF

PDF được đọc bằng `pdf-parse`.

Kết quả trung gian là danh sách:

```ts
interface ParsedPage {
  pageNumber: number;
  text: string;
}
```

Quy tắc:

- Giữ số trang PDF gốc.
- Loại page không có text sau khi làm sạch.
- PDF phải có ít nhất một page có tối thiểu `20` ký tự không phải whitespace.
- Nếu không có page nào đủ text, ném `DocumentParseError` với thông báo PDF có thể là scanned image không có selectable text.
- `parser.destroy()` luôn được gọi trong `finally`.

Hệ quả:

- PDF scan chỉ chứa ảnh sẽ không được OCR tự động.
- Nếu cần hỗ trợ scanned PDF, phải bổ sung OCR; hiện tại không được coi là lỗi embedding mà thất bại từ bước parse.

### 7.3. DOCX

DOCX được đọc bằng `mammoth.extractRawText()`.

- Toàn bộ DOCX hiện được trả về như một `ParsedPage` duy nhất.
- `pageNumber = 1`.
- DOCX không giữ pagination vật lý như PDF.
- Nếu text sau làm sạch rỗng, ném `DocumentParseError`.

Vì vậy citation DOCX thường có trang `1`, trong khi PDF giữ page thực tế.

### 7.4. Các lỗi parse

| Trường hợp | Kết quả |
|---|---|
| Extension không phải `.pdf`/`.docx` | `DocumentParseError` unsupported file type |
| PDF không có text chọn được | `DocumentParseError` scanned image |
| DOCX rỗng | `DocumentParseError` document contains no text |
| File hỏng/không đọc được | Exception từ parser, chuyển document sang `failed` |
| Không tạo được chunk | `Document contains no text`, chuyển `failed` |

---

## 8. Bước 4 — Semantic chunking

File: `backend/src/modules/documents/chunking.service.ts`.

### 8.1. Mục tiêu

Chunking không chỉ cắt văn bản theo số ký tự. Service cố gắng giữ ranh giới section và gắn mỗi chunk với ngữ cảnh tài liệu:

- section đang đứng.
- trang nguồn.
- model/category/doc type.
- tên file.

Điều này giúp:

- Retrieval có ngữ cảnh tốt hơn.
- Citation chỉ đúng page/section.
- Warranty policy có thể giữ tiêu đề như “Điều khoản bảo hành”.
- Error code/manual chunk không bị trộn không cần thiết với section khác.

### 8.2. Các hằng số chính

- `MAX_CHUNK_CHARS = 1200`.
- `CHUNK_OVERLAP = 150`.
- Section mặc định: `General`.

### 8.3. Nhận diện section

Service có danh sách keyword cho các nhóm:

- Specifications.
- Installation.
- Usage/Operation.
- Troubleshooting/Error codes.
- Safety.
- Warranty.
- Maintenance/Cleaning.
- Introduction/Overview.
- Recycling.
- Accessories.
- FAQ.

Các heading đánh số và prefix như `Phần`, `Chương`, `Mục`, `Section`, `Chapter`, `Part` được xử lý bởi prefix regex để giảm nhiễu khi xác định tiêu đề.

Các callout như `Warning`, `Caution`, `Note`, `Cảnh báo`, `Lưu ý` được xử lý riêng, tránh nhận nhầm thành running header.

### 8.4. Loại running header

Running-header detection xét mọi dòng; ngưỡng lặp là `max(3, ceil(số page × 0.3))`. Vì vậy một dòng ngắn lặp đủ nhiều page có thể bị loại khỏi nội dung section. Khi debug text biến mất, kiểm tra danh sách running headers trước khi kiểm tra embedding.

### 8.5. Chia chunk

Luồng logic:

```text
ParsedPage[]
  → detectRunningHeaders()
  → extractSegments()
  → mỗi segment giữ pageNumber + sectionTitle
  → splitSegment(text)
  → mỗi sub-chunk tối đa khoảng 1200 ký tự
  → overlap khoảng 150 ký tự
  → đánh số chunk_index tăng dần
```

Mỗi kết quả có dạng:

```ts
interface DocumentChunkInput {
  chunkIndex: number;
  content: string;
  metadata: {
    product_model: string | null;
    category: string | null;
    doc_type: string;
    page_number: number;
    file_name: string;
    section_title: string;
  };
}
```

### 8.6. Metadata theo product

Nếu document có product:

- `product_model` lấy từ `Product.modelCode`.
- `category` lấy từ `Product.category`.

Nếu document không gắn product:

- Hai trường này có thể `NULL`.
- Tài liệu chung vẫn có thể được truy vấn khi tool đặt `include_general_docs=True`.
- Warranty policy chung có thể được nhận diện theo manufacturer/file name trong các truy vấn brand-specific.

### 8.7. Điều kiện chunk rỗng

Nếu `chunkingService.chunk()` trả danh sách rỗng, quá trình dừng với lỗi `Document contains no text`. Raw chunk chưa được lưu vì bước lưu nằm sau chunking.

---

## 9. Bước 5 — Lưu raw chunks

Sau khi chunking xong, Backend tạo `DocumentChunk` cho từng chunk:

- `documentId`.
- `chunkIndex`.
- `content`.
- `embedding = null`.
- `metadata`.

Các chunk được lưu theo batch `RAW_CHUNK_SAVE_BATCH_SIZE = 100` để không tạo một transaction/request quá lớn.

```text
for chunks in batches_of_100:
    repository.save(batch)
```

Sau khi toàn bộ raw chunks lưu thành công:

```text
document.progress = 20
save(document)
```

### 9.1. Vì sao lưu raw chunk trước embedding?

Thiết kế này tách hai trách nhiệm:

- Backend chịu trách nhiệm parse/chunk và lưu nội dung/metadata.
- AI Service chịu trách nhiệm gọi embedding provider và cập nhật vector.

Lợi ích:

- Request trigger chỉ cần truyền `document_id` và metadata gọn nhẹ.
- Worker có thể lấy lại các chunk `embedding IS NULL` từ DB.
- Có thể tiếp tục hoặc reconcile các chunk pending.
- Không cần gửi toàn bộ nội dung tài liệu qua HTTP giữa Backend và AI Service.

Trạng thái trung gian này cũng có nghĩa:

> Có thể tồn tại document `processing` với chunk đã lưu nhưng chưa tra cứu được, vì `embedding` vẫn `NULL`.

---

## 10. Bước 6 — Backend trigger AI embedding

Backend gọi:

```http
POST /api/v1/ingest/trigger
Content-Type: application/json
```

Payload:

```json
{
  "document_id": "uuid",
  "total_chunks": 42,
  "metadata": {
    "product_model": "T2310VBTN",
    "category": "washing_machine",
    "doc_type": "manual",
    "file_name": "manual.pdf"
  }
}
```

Backend không gửi toàn bộ chunk content trong payload này. AI Service sẽ truy vấn các raw chunks theo `document_id`.

Timeout lấy từ `AI_INGEST_TIMEOUT_MS`, mặc định `300000ms` nếu không cấu hình.

Nếu AI Service trả non-2xx:

1. Backend đọc một đoạn body lỗi.
2. Tạo error message có status.
3. Chuyển document sang `failed`.
4. Ghi `error_message`.
5. Xóa các raw chunks của document.

Nếu trigger trả `202 Accepted`, AI Service đã tạo background task nhưng embedding chưa chắc đã hoàn tất.

---

## 11. Bước 7 — AI Service nhận trigger

File: `ai-service/app/api/ingest.py`.

Endpoint `/api/v1/ingest/trigger`:

1. Nhận `document_id`, `total_chunks`, metadata.
2. Publish ngay event `started` với progress `20`.
3. Tạo `asyncio.create_task(run_background_ingestion_job(...))`.
4. Đăng ký task theo `document_id`.
5. Trả `202 Accepted`.

Response có dạng:

```json
{
  "status": "accepted",
  "message": "Ingestion job started in background",
  "document_id": "uuid",
  "stream_url": "/api/v1/ingest/stream/<document_id>"
}
```

### 11.1. Đặc điểm background task

- Task chạy trong process AI Service.
- `AsyncSession` riêng được mở trong worker.
- Task được giữ trong `IngestionProgressBroadcaster._active_tasks`.
- Registry giữ task theo `document_id` nhưng hiện không chống trigger trùng; gọi lại trigger không phải retry idempotent an toàn.
- Task bị mất nếu AI Service restart; không có durable queue để resume batch.
- Backend bootstrap chỉ đánh dấu job `pending/processing` còn dang dở là `failed` và cleanup chunk của document failed; **không resume**.
- Worker cũng best-effort cập nhật `knowledge_documents` thành `completed/failed`, kể cả khi Backend monitor không nhận được SSE.
- Không có Redis/BullMQ trong kiến trúc hiện tại.

---

## 12. Bước 8 — Lấy pending chunks và embedding theo batch

File: `ai-service/app/core/ingest_service.py`.

Worker gọi `ingest_document_chunks(chunks=None)`.

Khi `chunks is None`, service:

1. Validate `document_id` là UUID.
2. Query các row của document có `embedding IS NULL`.
3. Sắp xếp theo `chunk_index ASC`.
4. Tính `total_pending`.
5. Dùng `expected_total_chunks` từ trigger nếu có.
6. Chia batch theo `batch_size`, mặc định `32`.

```sql
SELECT *
FROM document_chunks
WHERE document_id = :document_id
  AND embedding IS NULL
ORDER BY chunk_index ASC;
```

### 12.1. Trường hợp không còn pending chunk

Nếu `total_pending == 0`, worker phát `completed` với progress `100` và trả `0`; event này không tự chứng minh document có chunk. Có thể xảy ra khi:

- Worker được gọi lại sau khi embedding đã hoàn tất.
- Một task trước đó đã xử lý hết chunk nhưng progress proxy bị mất.
- Document không có chunk pending, kể cả document chưa có chunk nào.

Backend chỉ đếm `total_chunks > 0` và `missing_embedding_count = 0` trong nhánh reconcile khi stream lỗi/kết thúc bất thường. Với event `completed` nhận bình thường, consumer hiện ghi `completed/100` mà không đếm lại. Vì vậy `completed/100` là trạng thái nghiệp vụ, không phải một điều kiện SQL đầy đủ.

### 12.2. Kiểm tra tài liệu còn tồn tại

Trước mỗi batch, worker gọi `_ensure_document_still_exists()`.

- Nếu record trong `knowledge_documents` không còn, ném `DocumentDeletedError`.
- Nếu bảng không tồn tại trong test isolated, bỏ qua riêng lỗi `UndefinedTableError`.
- Nếu document bị xóa, worker dừng và phát event `error`.
- Database cascade chịu trách nhiệm xóa chunk khi document bị xóa.

### 12.3. Gọi embedding provider

Với mỗi batch:

1. Lấy `content` của các row.
2. Gọi `embedding_service.embed(batch_texts)`.
3. Bắt lỗi provider.
4. Kiểm tra response có danh sách vector.
5. Kiểm tra số vector đúng bằng số chunk trong batch.
6. Kiểm tra từng vector có đúng `768` chiều.
7. Gán vector vào row tương ứng.
8. `db.commit()`.
9. Tăng processed count.
10. Publish progress.

### 12.4. Validation vector

`_validate_batch_vectors()` bắt buộc:

- Response phải là list.
- Số vector phải khớp tuyệt đối số text.
- Mỗi vector phải là list/tuple.
- Mỗi vector phải có đúng `FIXED_EMBEDDING_DIMENSION = 768` phần tử.

Nếu provider trả thiếu vector, thừa vector hoặc sai dimension, batch thất bại. Không được ghi vector không hợp lệ vào DB.

### 12.5. Commit theo batch

Vector được commit sau từng batch, không đợi toàn bộ tài liệu.

Ví dụ tài liệu có 100 chunk, batch 32:

```text
Batch 1: chunk 0..31   → embed → commit
Batch 2: chunk 32..63  → embed → commit
Batch 3: chunk 64..95  → embed → commit
Batch 4: chunk 96..99  → embed → commit
```

Nếu batch 3 thất bại:

- Batch 1 và 2 đã có vector.
- Batch 3 và 4 có thể còn `NULL`.
- Worker phát lỗi.
- Backend có thể đánh dấu document `failed` và dọn chunk tùy đường xử lý.

Đây là lý do cần kiểm tra cả `status`, `progress` và số chunk thiếu embedding khi debug.

---

## 13. Bước 9 — Progress SSE của AI Service

Endpoint:

```http
GET /api/v1/ingest/stream/{document_id}
Accept: text/event-stream
```

### 13.1. `IngestionProgressBroadcaster`

Broadcaster trong process AI Service quản lý:

- Danh sách subscriber theo `document_id`.
- Event mới nhất theo document.
- Active background task.
- Replay event gần nhất cho subscriber kết nối trễ.

Khi subscriber đăng ký:

1. Nếu đã có latest event, phát ngay event đó.
2. Nếu latest là `completed` hoặc `error`, stream kết thúc.
3. Nếu chưa kết thúc, chờ queue event tiếp theo.
4. Khi nhận `completed`/`error`, stream kết thúc.
5. `finally` loại subscriber khỏi danh sách.

Latest state bị giới hạn tối đa khoảng 200 document key; key cũ nhất có thể bị loại khi vượt giới hạn.

### 13.2. Các event

#### `started`

```json
{
  "document_id": "uuid",
  "total_chunks": 42,
  "status": "processing",
  "progress": 20
}
```

#### `progress`

```json
{
  "document_id": "uuid",
  "processed_chunks": 32,
  "total_chunks": 42,
  "current_batch": 1,
  "total_batches": 2,
  "progress": 80
}
```

Progress batch được tính gần như:

```text
20 + 80 * processed_chunks / total_chunks
```

Worker giữ progress tối đa `99` cho đến event `completed`.

#### `completed`

```json
{
  "document_id": "uuid",
  "total_indexed": 42,
  "status": "completed",
  "progress": 100
}
```

#### `error`

```json
{
  "document_id": "uuid",
  "status": "failed",
  "error": "...",
  "progress": 0
}
```

---

## 14. Bước 10 — Backend theo dõi progress của AI Service

Sau khi trigger thành công, `DocumentsService.consumeAiProgressStream()` mở stream nội bộ tới AI Service.

Backend đọc event bằng `parseSseStream()` và cập nhật `knowledge_documents`.

### 14.1. Event `progress`

- Đọc `data.progress`.
- Chỉ cập nhật nếu progress mới lớn hơn progress hiện tại.
- Giới hạn tối đa `99`.
- Lưu vào database.

### 14.2. Event `completed`

Backend cập nhật:

```text
status = completed
progress = 100
error_message = null
```

Sau đó kết thúc `processDocumentAsync()`.

### 14.3. Event `error`

Backend:

1. Đọc error text.
2. Ném lỗi nội bộ.
3. Catch ở `processDocumentAsync()`.
4. Ghi `status = failed` và `error_message`.
5. Xóa chunk của document.

### 14.4. Stream kết thúc bất thường — ba ca phải tách riêng

Nếu stream không mở được, trả non-2xx, không có body, bị disconnect hoặc kết thúc trước `completed`, Backend không có đủ bằng chứng để gọi ngay là worker lỗi. Có ba ca:

1. **Mất SSE nhưng worker còn chạy/đã commit:** Backend reconcile một lần từ DB. Nếu `total_chunks > 0` và `missing_embeddings = 0`, đánh dấu `completed`.
2. **Worker đã phát `error`:** monitor nhận event, chuyển document `failed`, lưu error và cleanup chunk trong đường `processDocumentAsync()`. Tuy nhiên AI worker cũng tự ghi `failed` best-effort; nếu chỉ nhìn DB cần nhớ batch đã commit có thể còn lại.
3. **AI Service restart làm mất task:** không có worker để tiếp tục. Backend monitor có thể chỉ kiểm tra DB một lần rồi giữ `processing` nếu còn chunk thiếu vector; đây là trạng thái cần runbook xử lý, không phải resume tự động.

Nếu stream bị mất trong khi worker chưa báo lỗi, catch giữ `processing` và giữ chunk để tránh xóa nhầm batch đã commit. Nếu muốn dọn/đánh dấu failed phải kiểm tra worker log, AI restart và Backend bootstrap. Backend bootstrap ở lần restart của Backend mới đánh dấu các job dở là `failed` và cleanup; nó không resume.

---

## 15. Bước 11 — Frontend nhận progress

Frontend không nhất thiết kết nối trực tiếp tới AI Service. Frontend gọi proxy của Backend bằng admin JWT:

```http
GET /api/v1/documents/:id/progress-stream
Authorization: Bearer <admin-JWT>
Accept: text/event-stream
```

Backend `streamDocumentProgress()`:

1. Kiểm tra document tồn tại.
2. Nếu `completed`, phát ngay event `completed` với progress 100.
3. Nếu `failed`, phát ngay event `error` với field `error` chứa `errorMessage`.
4. Nếu đang xử lý, phát event `started` dựa trên DB.
5. Mở stream nội bộ tới AI Service.
6. Proxy event về Frontend và cập nhật DB best-effort.
7. Hủy upstream khi subscriber đóng kết nối.

Admin UI hiện có **hai cơ chế**: mở progress SSE và polling `GET /api/v1/documents/:id/status` mỗi 2,5 giây cho các document đang hoạt động. Payload AI `progress` không có field `status`, nên parser UI bỏ qua frame đó dù proxy vẫn ghi progress vào DB. Nếu proxy mất upstream, nó có thể phát `error` với `status: failed` mà không ghi failed vào DB; UI cache trạng thái đó và có thể ngừng polling. Khi debug phải đối chiếu SSE, REST status và DB; không kết luận worker hỏng chỉ vì UI đứng hoặc báo lỗi.

Nếu UI kết nối muộn sau khi document đã hoàn tất hoặc thất bại, Backend trả trạng thái cuối ngay thay vì buộc UI chờ một worker event đã mất.

File Frontend tham chiếu:

- `frontend/src/services/documents.ts`
- `frontend/src/components/DocumentTable.tsx`

---

## 16. Bước 12 — Hoàn tất ingestion

**Invariant readiness mong muốn** của một document hoàn chỉnh là:

- `knowledge_documents.status = completed`.
- `knowledge_documents.progress = 100`.
- `total_chunks > 0`.
- `missing_embeddings = 0`.
- Vector hợp lệ 768 chiều.

Nhưng điều kiện SQL thực tế của Hybrid Search chỉ là:

```sql
embedding IS NOT NULL
```

Do đó `embedding IS NOT NULL` là điều kiện trực tiếp để chunk tham gia retrieval. `status = completed` là trạng thái nghiệp vụ ở document level, **không phải retrieval gate hiện tại**. Chunk đã có vector có thể xuất hiện khi document còn `processing`, hoặc sau `failed` nếu cleanup chưa hoàn tất. Ngược lại `completed/100` có thể được phát cho document có `total_chunks = 0` trong nhánh worker không còn pending; cần chạy hai COUNT ở §47.2 để xác nhận readiness thật.

---

## 17. Re-ingest và đường ingest trực tiếp

AI Service có endpoint phụ:

```http
POST /api/v1/ingest
```

Endpoint này nhận trực tiếp danh sách chunks trong request. Nó tồn tại để tương thích hoặc dùng trong luồng đặc biệt/test.

### 17.1. Khác biệt với trigger flow

| Đặc điểm | Trigger flow | Direct ingest |
|---|---|---|
| Nơi parse/chunk | Backend | Caller gửi chunks sẵn |
| Raw chunk trước embedding | Có | Không bắt buộc |
| AI worker nền | Có | Không, xử lý trong request |
| Progress SSE | Có | Không phải luồng chính |
| Batch mặc định | 32 vector/batch | 32 vector/batch |
| Re-ingest | Worker lấy pending chunks | Xóa chunk cũ trước khi add mới |
| Response | `202 Accepted` | Response số chunk đã index |

### 17.2. Direct ingest contract và algorithm

Request nhận `document_id` tùy chọn và `chunks`; kích thước batch lấy từ cấu hình service, không phải payload:

```json
{
  "document_id": "613dff79-9c7e-4412-8e65-bbbafb089279",
  "chunks": [
    {
      "chunk_index": 0,
      "content": "Nội dung đã chunk",
      "metadata": {"page_number": 1, "doc_type": "manual"}
    }
  ]
}
```

Response là `{ "document_id": "...", "chunks_indexed": 1 }` theo route hiện tại. Nếu `chunks: []`, response `chunks_indexed = 0` và dữ liệu cũ **không bị xóa**. Nếu danh sách không rỗng, worker embed toàn bộ batch trước rồi mới xóa chunk cũ và insert mới trong transaction; direct ingest không phát SSE và không cập nhật `knowledge_documents`.

1. Validate `document_id` nếu có; nếu tích hợp với Backend, đây phải là UUID của document hiện hữu.
2. Nếu `batch_size < 1`, lỗi. `INGEST_BATCH_SIZE` là cấu hình mặc định `32`, không phải request field bắt buộc.
3. Lấy content của chunks.
4. Embed từng mini-batch.
5. Validate count/dimension.
6. Nếu có `document_id`, xóa toàn bộ chunk cũ của document.
7. Tạo records mới với vector đã có, giữ `chunk_index/content/metadata` caller gửi.
8. `db.add_all()` rồi commit.
9. Trả số chunk đã index.

Trigger flow cũng yêu cầu UUID hợp lệ và `total_chunks >= 1`, nhưng không đối chiếu con số đó với số row raw thực tế; metadata trong trigger không được worker dùng để ghi lại metadata chunk. Registry không chống trigger trùng, nên không coi gọi lại trigger là retry idempotent.

Xóa chunk cũ trước khi ghi mới giúp tránh dữ liệu vector/FTS cũ bị trùng trong trường hợp re-ingest.

---

## 18. Restart, delete và cleanup ingestion

### 18.1. Backend restart

Khi Backend bootstrap:

1. Tìm document đang `pending` hoặc `processing`.
2. Đánh dấu chúng là `failed`.
3. Ghi `Processing was interrupted by a server restart...`.
4. Xóa chunk của các document `failed`.

Điều này phản ánh worker xử lý tài liệu là in-process, không phải durable queue.

### 18.2. AI Service restart

Background task và broadcaster nằm trong memory của AI Service. Khi process restart:

- Task đang chạy bị mất.
- Subscriber SSE bị mất.
- Latest broadcaster state bị mất.
- Raw chunks có thể vẫn còn trong DB.
- Backend cần phát hiện stream lỗi hoặc trạng thái chưa hoàn tất để reconcile/fail.

Không có job queue bên ngoài để tự khôi phục batch đang chạy.

### 18.3. Xóa document trong lúc ingest

Backend bảo vệ endpoint delete:

- Nếu document `pending` **hoặc** `processing`, API trả `409`.
- Khi được phép xóa, service chủ động xóa `document_chunks` rồi xóa document trong cùng transaction; FK cascade vẫn là ràng buộc DB.
- File vật lý được xóa bằng `fs.promises.unlink` sau transaction; lỗi unlink chỉ được log.
- Worker AI kiểm tra document còn tồn tại trước mỗi batch và abort nếu document bị xóa. Đây không phải chuyển một row đã xóa sang `failed`.

### 18.4. Cleanup khi thất bại

Các đường lỗi cố gắng:

- Cập nhật `status = failed`.
- Lưu error message tối đa 500 ký tự ở Backend worker.
- Xóa chunk liên quan.
- Không để raw chunk lỗi tiếp tục làm nhiễu retrieval.

Nếu cả việc update status hoặc delete chunk cũng lỗi, log sẽ ghi lỗi cleanup; maintainer phải kiểm tra DB thủ công.

---

## 19. Ingestion state machine

```mermaid
stateDiagram-v2
    [*] --> PENDING: upload lưu document
    PENDING --> PROCESSING: processDocumentAsync bắt đầu
    PROCESSING --> PROCESSING: parse/chunk/raw chunks
    PROCESSING --> PROCESSING: embedding batch + progress
    PROCESSING --> COMPLETED: worker báo completed hoặc reconcile đủ vector
    PROCESSING --> FAILED: parse/trigger/provider/vector lỗi
    PENDING --> FAILED: Backend restart
    PROCESSING --> FAILED: Backend restart
    PROCESSING --> PROCESSING: mất SSE và chưa đủ vector
    COMPLETED --> [*]
    FAILED --> [*]
```

Chi tiết cần nhớ:

- `progress = 20` không có nghĩa vector đã tồn tại.
- `progress = 99` không phải completed.
- **Invariant mong muốn:** `completed` chỉ phát khi có ít nhất một chunk, mọi chunk cần tra cứu đã commit vector và Backend ghi nhận trạng thái.
- **Runtime caveat:** worker vẫn phát `completed` khi `total_pending == 0`, và một số consumer nhận event này mà không recount; phải xác minh bằng COUNT.
- Mất progress stream có thể được reconcile từ chunk state, nhưng monitor hiện chỉ kiểm tra một lần.

---

# PHẦN B — LUỒNG CÂU HỎI ĐẾN CÂU TRẢ LỜI

## 20. Tổng quan end-to-end

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant FE as Frontend
    participant NG as Nginx
    participant BE as NestJS Backend
    participant DB as PostgreSQL
    participant AI as FastAPI AI Service
    participant G as LangGraph Agent
    participant MCP as MCP Tool
    participant HS as Hybrid Search
    participant LLM as LLM Provider

    User->>FE: Nhập câu hỏi
    FE->>NG: POST /api/v1/chat/stream + JWT
    NG->>BE: Forward request
    BE->>BE: JWT + conversation ownership
    BE->>DB: Tạo/kiểm tra conversation
    BE-->>FE: conversation_meta nếu conversation mới
    BE->>DB: Lưu user message
    BE->>DB: Lấy tối đa 9 history messages
    BE->>AI: POST /api/v1/chat/stream
    alt Preflight khớp câu cố định
        AI->>AI: Chọn câu trả lời mà không gọi LLM hoặc tool
    else Luồng tra cứu thông thường
        AI->>G: Chuẩn bị system prompt, history và câu hiện tại
        G->>LLM: Messages + tool schemas
        LLM-->>G: AIMessage có tool call
        G->>MCP: Chạy tool với args đã qua guard nếu có
        MCP->>HS: Query và bộ lọc
        HS->>DB: Vector + FTS + RRF
        DB-->>HS: Chunk và metadata
        HS-->>MCP: Kết quả SQL đã lọc
        MCP-->>G: Evidence đã định dạng
        G->>LLM: Messages + AIMessage + ToolMessage JSON
        LLM-->>G: Text lượt cuối
        G-->>AI: Respond giữ text, thay fallback hoặc báo lỗi
    end
    AI-->>BE: Khi thành công: text, metadata, timing, done
    BE-->>FE: Relay text và metadata công khai
    BE->>DB: Lưu assistant message khi nhận done
    BE-->>FE: Proposal nếu hợp lệ, rồi done sau khi DB commit
```

---

## 21. Bước 1 — Frontend gửi câu hỏi

Frontend gọi:

```http
POST /api/v1/chat/stream
Authorization: Bearer <JWT>
Content-Type: application/json
Accept: text/event-stream
```

Payload tối thiểu:

```json
{
  "conversation_id": null,
  "message": "Máy giặt báo lỗi OE, tôi cần làm gì?"
}
```

Frontend không nên tự gửi toàn bộ history. Backend lấy history từ database để:

- Đảm bảo message thuộc đúng user.
- Tránh client giả mạo context.
- Duy trì giới hạn history nhất quán.
- Làm PostgreSQL trở thành source of truth.

---

## 22. Bước 2 — Backend xác thực và quản lý conversation

File:

- `backend/src/modules/chat/chat.controller.ts`
- `backend/src/modules/chat/chat.service.ts`

### 22.1. JWT và ownership

`ChatController` dùng `JwtAuthGuard`.

Nếu có `conversation_id`:

1. Backend gọi `checkOwnership(conversation_id, user.id)`.
2. Conversation không tồn tại → `404`.
3. Conversation thuộc user khác → `403`.
4. Không mở SSE headers trước khi kiểm tra xong, để lỗi vẫn trả HTTP JSON chuẩn.

Nếu không có `conversation_id`:

1. Tạo title bằng 50 ký tự đầu của message.
2. Tạo conversation với `status = active`.
3. Lưu vào DB.
4. Đánh dấu `isNew = true`.

### 22.2. Mở SSE

Sau khi conversation hợp lệ, Backend đặt:

```http
Content-Type: text/event-stream; charset=utf-8
Cache-Control: no-cache, no-transform
Connection: keep-alive
X-Accel-Buffering: no
```

Backend gọi `flushHeaders()` nếu có.

Nếu conversation mới, phát:

```text
event: conversation_meta
data: {"conversation_id":"...","title":"..."}
```

### 22.3. Client disconnect

Backend tạo `AbortController`.

Khi response đóng trước khi hoàn tất:

- `abortController.abort()`.
- Không tiếp tục ghi response.
- Signal được truyền cho fetch tới AI Service.
- Upstream fetch/stream có thể bị hủy để tiết kiệm tài nguyên và quota LLM.

---

## 23. Bước 3 — Lưu user message và lấy history

`saveUserMessageAndGetHistory()` thực hiện:

1. Transaction insert user message.
2. Cập nhật `chat_conversations.updated_at`.
3. Query history loại trừ message vừa insert.
4. Sắp xếp mới nhất trước.
5. Lấy tối đa 9 message.
6. Đảo ngược thành thứ tự cũ → mới.
7. Map sender thành `role = user|assistant`.

Payload chuyển AI Service có dạng:

```json
{
  "conversation_id": "uuid",
  "history": [
    {"role": "user", "content": "..."},
    {"role": "assistant", "content": "..."}
  ],
  "query": "Câu hỏi hiện tại"
}
```

Giới hạn context cấp ứng dụng:

```text
history tối đa 9 messages
+ query hiện tại 1 HumanMessage
= tối đa 10 message hội thoại
```

System instruction được thêm riêng trong AI Service, không tính vào con số history trên.

---

## 24. Bước 4 — Backend gọi AI Service

`ChatService.callAiStream()` gọi:

```http
POST ${AI_SERVICE_URL}/api/v1/chat/stream
```

Headers:

- `Content-Type: application/json`.
- `Accept: text/event-stream`.
- `Authorization: Bearer <TICKET_DISPATCH_SECRET>` nếu secret hợp lệ.

Secret này cho phép AI Service phân biệt request nội bộ Backend với request trực tiếp từ client. Một số metadata nhạy cảm như `suggested_action` và `mcp_tool_logs` chỉ được phát trong trường hợp trusted backend.

### 24.1. Lỗi khi gọi AI Service

Route Backend mở HTTP response SSE trước khi fetch AI, nên nhiều lỗi sau đó không thể đổi thành HTTP `503`/`502` cho browser; chúng trở thành frame SSE `event: error` trên response HTTP 200.

| Trường hợp | Backend phản hồi Frontend |
|---|---|
| Fetch không kết nối được | SSE `error` dịch vụ AI quá tải |
| AI trả non-2xx sau khi route đã mở | SSE `error`, không phải HTTP non-2xx của chat stream |
| AI trả 200 nhưng không có body | SSE `error` |
| Client đã disconnect | Dừng yên lặng, không ghi tiếp |
| Lỗi trong relay | SSE `error` generic nếu response chưa kết thúc |

HTTP `429/502/504` vẫn có thể xuất hiện ở endpoint AI non-stream hoặc trước khi Backend mở stream. Debug chat production bằng raw SSE frame trước, rồi mới xem logs.

---

## 25. Bước 5 — FastAPI nhận request

File: `ai-service/app/api/chat.py`.

Có hai endpoint:

- `POST /api/v1/chat`: non-streaming, trả JSON.
- `POST /api/v1/chat/stream`: streaming SSE, được Backend sử dụng cho chat production.

`ChatRequest` hỗ trợ các trường như:

- `message` hoặc `query`.
- `history`.
- `model`.
- `temperature`.
- `product_model`.
- `conversation_id`/`session_id`.

AI Service không query trực tiếp bảng `chat_messages`. Nó dùng history đã nhận trong request.

### 25.1. Trusted backend và boundary bảo mật

Backend gửi `Authorization: Bearer <TICKET_DISPATCH_SECRET>` để AI Service nhận diện trusted request. Secret này hiện chủ yếu gate metadata nhạy cảm:

- `suggested_action`.
- `mcp_tool_logs`.

AI Service **không reject chat request chỉ vì thiếu hoặc sai secret**; request không trusted vẫn có thể chạy agent và nhận `citation`/`safety_warning`. Vì vậy không được mô tả secret này như authentication bắt buộc của AI chat endpoint. Public boundary hiện là JWT/ownership ở Backend và network/container boundary; nếu expose AI Service trực tiếp cần bổ sung auth route riêng.

Trusted request có thể nhận các metadata event:

- `citation`.
- `safety_warning`.
- `suggested_action`.
- `mcp_tool_logs`.

Request không trusted chỉ nhận:

- `citation`.
- `safety_warning`.

### 25.2. Agent stream

AI Service gọi `agent.stream(...)`, nhưng `HAgentService.stream()` chỉ yield sau khi graph ngoài `process → respond` hoàn tất. Các vòng LLM/tool và `ToolMessage` không được gửi dần cho browser.

Sau graph, stream production phát:

- Các string chunk của **final answer** dưới dạng `event: token`.
- `AgentStreamMetadata` dưới dạng citation/warning/action/log theo trusted policy.
- `timing`, rồi `done` với `status = completed`.

Nếu `LLMProviderError` hoặc timeout:

- Phát `event: error`.
- Kèm code lỗi phù hợp.

Nếu exception chưa phân loại:

- Phát thông báo AI không thể hoàn tất lượt chat.

`ttft` đo từ lúc bắt đầu lượt tới chunk final đầu tiên do AI Service phát, sau các vòng reasoning/tool-calling; không phản ánh provider chunk đầu tiên. Provider call hiện có timeout mặc định khoảng `18s/attempt`, tối đa một retry đủ điều kiện, có thể tôn trọng `Retry-After`, fallback model/provider nếu cấu hình, và timeout toàn graph `60s`.

---

## 26. Bước 6 — LangGraph chuẩn bị context

File: `ai-service/app/services/agents/graph/workflow.py`.

### 26.1. System instruction

Agent tạo SystemMessage chứa các nguyên tắc:

- Chỉ trả lời từ MCP evidence.
- Ưu tiên `lookup_error_code` khi có mã lỗi cụ thể.
- Nếu chỉ có triệu chứng, gọi `search_user_manuals`.
- Mọi câu hỏi bảo hành phải gọi `check_warranty_policy`.
- Giữ nguyên brand/model khi thử lại.
- All-brand phải trả lời tách theo hãng có tài liệu.
- Không dùng tài liệu một hãng làm chính sách hãng khác.
- Chỉ liệt kê điều khoản exclusion thật sự khi hỏi “không được bảo hành”.
- Không biến phí, điều kiện phục vụ, khuyến nghị sử dụng thành exclusion.
- Không tự tạo nguồn citation.
- Khi cần Ticket, chỉ gọi `propose_support_ticket`.
- Không đưa tool call/log nội bộ vào câu trả lời.

### 26.2. Graph state và input thực sự gửi provider

`HAgentService` chạy graph ngoài `process → respond`. `process` mở graph con mới với `messages=[]` và metadata của request. Graph con chạy `prepare_context → agent_call`, lặp `tool_executor → agent_call` nếu có tool call và chưa đạt giới hạn, rồi trả về `respond`. Reducer `add_messages` gộp update của từng node vào `ProcessState.messages`.

`_prepare_context_node()` tạo `SystemMessage(_build_system_instruction(metadata.product_model))` nếu chưa có system message, đổi history không rỗng thành `HumanMessage`/`AIMessage`, thêm câu hỏi hiện tại dưới dạng `HumanMessage`, rồi đánh dấu `context_prepared`. History do NestJS lấy tối đa 9 message và chỉ chứa `role/content`: citation, tool call/result và log của lượt trước không được phục hồi. Gọi trực tiếp AI API không có cap 9 này. Chỉ `product_model` truyền rõ trong metadata sinh dòng `Model thiết bị: …`; model suy luận phục vụ tool args không tự được chèn vào system prompt.

Ví dụ với user hỏi mã `OE` (bỏ bớt trường để dễ đọc):

```text
Lượt 1: [SystemMessage, ...history, HumanMessage("Máy giặt báo OE?")]
         + tool definitions (name, description, JSON input schema)
Output: AIMessage(tool_calls=[lookup_error_code(error_code="OE", id="call_1")])

Lượt 2: [SystemMessage, ...history, HumanMessage, AIMessage(tool_calls),
         ToolMessage(name="lookup_error_code", tool_call_id="call_1",
                     content=JSON kết quả tool, gồm cause/steps/safety_notes/source/citations)]
         + cùng tool definitions
Output: AIMessage(text hoặc tool_calls tiếp theo)
```

Tool `ToolMessage` chứa JSON serialize từ kết quả tool, **không** phải mọi row DB. Model không đọc `ProcessState.metadata`, tool logs, registry thực thi hay mảng citation SSE riêng. Nó chỉ thấy source/citation nếu thông tin đó có trong JSON của tool, hoặc được nhắc lại trong text history. JSON của tool là thứ cần đối chiếu trước khi kết luận model đã nhìn thấy một chunk.

`agent_call` dùng nhiệt độ `0.0` nếu chưa có citation trong metadata lúc bắt đầu node; nếu đã có, dùng override từ request hoặc `LLM_TEMPERATURE`. Vì nhiệt độ được xác định **trước** prefetch, evidence từ lần prefetch đầu không làm đổi nhiệt độ của chính lượt đó. Request có thể truyền `temperature`, nhưng round đầu thường bắt đầu ở `0.0`; override chỉ được xem xét ở round sau khi metadata citation đã tồn tại.

### 26.3. Product model inference

Agent có thể suy luận model từ:

- `metadata.product_model` nếu được truyền rõ.
- Current message.
- Các user message trong history.

Regex hiện tìm dạng model uppercase đủ dài hoặc có pattern chữ-số. Brand đã biết không được coi là product model.

Điểm bảo vệ quan trọng:

- Query hiện tại có brand rõ → ưu tiên scope/model trong query hiện tại.
- All-brand → bỏ product model được lấy từ history.
- Brand chưa có alias tĩnh vẫn được giữ làm search scope.
- Không để model của LG trong history làm nhiễm query Sony hiện tại.

---

## 27. Bước 7 — Preflight và warranty prefetch

### 27.1. Preflight trả lời trước graph

`HAgentService._preflight()` gọi `preflight_answer()` trước khi tạo graph. Một số greeting, câu ngoài phạm vi cố định và câu hỏi warranty quá chung khi chưa có history/model có thể nhận câu trả lời cố định ngay. Nhánh này không gọi LLM, không gọi MCP và không tạo citation. Vì vậy không phải mọi request đều đi qua retrieval-backed happy path.

### 27.2. Warranty prefetch và guard

Prefetch không phải một router độc lập cho mọi câu hỏi. `_prefetch_warranty_evidence()` chỉ chạy khi:

- current query **hoặc history** có chữ “bảo hành”; và
- có model suy luận được, brand scope hoặc all-brand.

Nó gọi `check_warranty_policy` trước lượt LLM đầu, thu metadata citation/safety/action ở ngoài message state, đồng thời tạo một cặp `AIMessage(tool_calls)` + `ToolMessage` để đưa vào **call_messages của lượt đó**. Cặp prefetch này không được ghi lại vào `ProcessState.messages` để các lượt sau tự động nhìn thấy; lượt sau chỉ thấy nếu tool executor chạy lại và append `ToolMessage`.

Sau mỗi lượt LLM, guard code có thể ép một tool call nếu LLM bỏ qua manual/warranty, hoặc thử lại một lần với query đã mở rộng khi manual/warranty trả `no_result`. Đây là guard có điều kiện, không phải classifier/router cứng cho toàn bộ intent.

### 27.3. Scope key

Workflow dùng `_warranty_scope_key()` để reuse kết quả prefetch theo scope và `product_model`, không so toàn bộ query hoặc exclusion intent. Scope key phân biệt `("all", None)` với brand canonical/brand chưa có alias. Khi query hiện tại có brand và model, executor bảo vệ một số scope/all-brand invariant, nhưng không nên mô tả đây là đảm bảo tuyệt đối rằng mọi model do LLM truyền đều bị thay thế.

### 27.3. Scope key

Workflow dùng `_warranty_scope_key()` để phân biệt:

- `("all", None)` cho all-brand.
- `("brand", "LG")` cho LG.
- `("brand", "Sony")` cho Sony chưa có alias.
- Brand `None` cho query chưa nhận diện được scope.

Mục tiêu là không tái sử dụng evidence được prefetch cho một scope khác.

---

## 28. Bước 8 — Chọn intent và MCP tool

Agent bind toàn bộ tool từ `MCP_TOOLS_REGISTRY`; đây là **LLM tool-calling có preflight/guard**, không phải một intent classifier với mỗi nhánh là một node router cứng.

```mermaid
flowchart TD
    Q[Current query] --> P{Preflight match?}
    P -->|Có| F[Fixed answer; không LLM/MCP]
    P -->|Không| W[Chuẩn bị context và prefetch bảo hành nếu đủ điều kiện]
    W --> A[LLM đọc messages và tool schemas]
    A --> G{Tool call hoặc guard tạo tool call?}
    G -->|Có, còn lượt| T[MCP tool executor]
    T --> A
    G -->|Không hoặc hết lượt| O[Respond: text / no-source / error]
```

`MAX_TOOL_ROUNDS = 5` đếm lượt gọi model. Nếu lượt thứ 5 vẫn phát tool call, tool call đó không được chạy vì graph kết thúc theo giới hạn.

### 28.1. `lookup_error_code`

LLM thường chọn tool này khi user cung cấp mã lỗi cụ thể như `OE`, `IE`, `dE`, `UE`; không có router mã lỗi riêng. Tool dùng `exact_keyword=code`, `top_k=3`, `vector_weight=1.0`, `fts_weight=1.35`, `doc_type=None` và có thể match mọi loại document nếu chunk phù hợp. Output định dạng cho model có `cause`, `steps`, `safety_notes`, `source`, `citations`; không phải nguyên list raw chunk.

Không được biến cả câu mô tả triệu chứng thành `error_code`.

### 28.2. `search_user_manuals`

LLM dùng khi user mô tả triệu chứng nhưng không có mã lỗi cụ thể. Tool hiện chỉ truy vấn `doc_type = manual` (không phải `manual/guide`), mặc định `top_k=5`, phạm vi `1..20`, với trọng số vector/FTS `1.0/0.7`. Query giữ keyword triệu chứng và loại thiết bị; agent không cần hỏi model trước khi thử retrieval nếu có thể tìm theo triệu chứng.

Nếu lần đầu là `no_result`, workflow chỉ có thể thử thêm một lần cho manual/warranty khi chưa có citation/tool error và args thực sự thay đổi; không phải retry tự động cho mọi tool.

### 28.3. `check_warranty_policy`

LLM thường chọn tool này cho câu hỏi bảo hành/chính sách; prefetch/guard có thể chạy trước hoặc ép tool call nếu điều kiện scope đủ. Cần bảo toàn brand, product model chính xác nếu user cung cấp, all-brand scope và exclusion intent. Không coi một alias tĩnh là bảo vệ tuyệt đối: brand chưa có alias có thể được nhận diện bằng heuristic.

### 28.4. `propose_support_ticket`

Tool chỉ tạo proposal. Agent không được gọi execution tool và tool này không tạo row `support_tickets`. Sau khi user xác nhận, Backend dùng luồng confirmation/internal callback riêng được mô tả ở §44.

---

## 29. Bước 9 — Warranty scope routing

File: `ai-service/app/mcp/tools/brands.py` và `check_warranty_policy.py`.

### 29.1. Brand-specific

Ví dụ:

```text
LG có chính sách bảo hành thế nào?
Sony: sản phẩm có được bảo hành không?
Philips, trường hợp nào không được bảo hành?
```

Hệ thống cố gắng tạo `brand_scope`:

- Nếu brand nằm trong alias map → chuẩn hóa về tên canonical.
- Nếu không nằm trong alias map → nhận diện brand ở đầu query hoặc sau `hãng/thương hiệu`.
- Brand chưa có alias vẫn được truyền làm constraint search.

### 29.2. All-brand

Ví dụ:

```text
Tất cả hãng, bao gồm LG, có chính sách gì?
Những trường hợp không được bảo hành của các hãng?
Mọi thương hiệu có quy định thế nào?
```

All-brand có độ ưu tiên cao hơn brand token nếu câu chứa marker rõ như `tất cả` hoặc `mọi`.

Khi all-brand:

- Không truyền brand filter.
- Không dùng product model lịch sử để thu hẹp query.
- Tìm evidence trên toàn bộ warranty corpus.
- Câu trả lời phải chia theo brand/document có bằng chứng.

Ngược lại, câu như `các hãng LG` không tự động được coi là all-brand nếu alias/heuristic nhận diện LG là một scope brand. Đây là hành vi phụ thuộc nhận diện hiện tại; không bảo đảm với mọi tên hãng chưa có alias.

### 29.3. Tool call tiếp theo không được đổi scope

Khi current query có scope rõ, executor có một số bảo vệ:

- all-brand ép query hiện tại và bỏ `product_model`;
- brand hiện tại có thể thay query của tool nếu scope key xung đột;
- query all-brand không được thu hẹp chỉ vì model đến từ history/tool call.

Tuy nhiên, việc reuse prefetch chỉ so scope key + model, và khi query brand có model, executor không luôn ép model LLM truyền phải bằng model được suy luận từ query. Khi debug warranty, ghi lại current query, tool args, scope key, model và các search query thực tế thay vì giả định invariant đã được đảm bảo tuyệt đối.

---

## 30. Bước 10 — `check_warranty_policy`

File: `ai-service/app/mcp/tools/check_warranty_policy.py`.

### 30.1. Input

```json
{
  "query": "LG không được bảo hành trường hợp nào?",
  "product_model": "T2310VBTN"
}
```

`product_model` là optional nhưng `query` bắt buộc.

### 30.2. Xác định filter

```text
all_brands = is_all_brands_query(query)
brand = None nếu all_brands, ngược lại brand_scope(query)
product_model = None nếu all_brands, ngược lại input product_model
```

Nếu không có model, brand hoặc all-brand thì tool trả danh sách rỗng để tránh tra cứu warranty không có scope.

### 30.3. Exclusion keywords

Tool nhận diện các cụm:

- `không thuộc điều kiện bảo hành`.
- `không bao gồm`.
- `không áp dụng`.
- `không được bảo hành`.

Nếu query chứa một trong các cụm này, tool chạy search cho từng exact keyword song song bằng `asyncio.gather`.

### 30.4. Query Hybrid Search

Mỗi lần search truyền:

- `doc_type = warranty_policy`.
- `product_model` theo scope.
- `brand` theo scope.
- `include_general_docs = true`.
- `exact_keyword` nếu là exclusion query.
- `vector_weight = 1.0`.
- `fts_weight = 0.8`.
- `top_k = 5` cho brand-specific.
- `top_k = 1000` **cho mỗi search** trong all-brand hiện tại; sau đó kết quả được nối và dedupe, không có global top-1000 hoặc rerank toàn cục.

Với all-brand exclusion, tool có thể chạy bốn search song song theo các exact keyword. Vì vậy `1000` là giới hạn từng search, không phải giới hạn cuối của toàn bộ câu trả lời.

### 30.5. Lọc evidence exclusion

Sau Hybrid Search, row phải:

- Chứa exact keyword trong content.
- Có chữ “bảo hành” trong content hoặc `section_title`.

Mục tiêu là tránh trả một đoạn tình cờ có chữ “không áp dụng” nhưng không thuộc chính sách bảo hành.

### 30.6. Focus nội dung

`_focus_exclusion_content()` lấy vùng quanh exclusion phrase và loại một số dòng guidance như:

- `nên dùng`.
- `không dùng cho nội dung`.
- `thời gian hiển thị`.
- `không nên vượt quá`.

Đây là lớp giảm nhiễu cho LLM. Nó không thay thế yêu cầu grounding; system instruction vẫn yêu cầu chỉ liệt kê exclusion được tài liệu nói rõ.

### 30.7. Dedupe và citation

Tool loại trùng dựa trên:

```text
(file_name, page_number, snippet hoặc content)
```

Mỗi `WarrantyPolicyChunk` giữ:

- `content`.
- `file_name`.
- `page_number`.
- `doc_type`.
- `section_title`.
- `snippet`.

---

## 31. Bước 11 — Hybrid Search chi tiết

File: `ai-service/app/core/hybrid_search.py`.

Hybrid Search kết hợp hai tín hiệu:

1. Semantic/vector similarity.
2. PostgreSQL full-text/exact keyword.

```mermaid
flowchart LR
    Q[Query text] --> HARD[Hard filters]
    HARD --> EMB[Embedding service]
    HARD --> FTS[plainto_tsquery + exact pattern]
    EMB --> V[Vector candidates]
    FTS --> K[FTS candidates]
    V --> RRF[RRF merge by chunk ID]
    K --> RRF
    RRF --> LIMIT[ORDER BY + SQL LIMIT top_k]
    LIMIT --> SIM[Python similarity filter]
    SIM --> META[Content + metadata + citation]
```

### 31.1. Query embedding

1. Lấy embedding service qua dependency/factory.
2. Gọi `embed(query_text)`.
3. Lấy `embedding` từ response.
4. Validate đúng một vector.
5. Validate dimension `768`.
6. Chuyển thành chuỗi vector cho pgvector.

Nếu embedding query lỗi, retrieval không có kết quả hợp lệ và exception đi lên workflow/tool error path.

### 31.2. Hard filter trước hai nhánh

Cả vector và FTS đều chỉ xét row thỏa các điều kiện SQL, trong đó bắt buộc:

```sql
embedding IS NOT NULL
```

Có thể áp dụng thêm `doc_type`, `product_model`, `brand`, `include_general_docs` và `exact_keyword`. `exact_keyword` là regex không phân biệt hoa thường, có boundary ký tự chữ/số; đây là **lọc cứng trước cả hai nhánh**, không chỉ là bonus điểm FTS. Ví dụ mã lỗi exact còn lại dù similarity thấp; ngược lại row FTS-only không match exact filter sẽ không vào RRF.

### 31.3. Product model filter

Nếu có model:

- Match chính xác không phân biệt hoa thường với `metadata.product_model`.
- Nếu `include_general_docs = true`, cho phép tài liệu không có product model nếu tài liệu chung khớp manufacturer của product được yêu cầu; fallback general theo model còn yêu cầu query có ít nhất một document của product qua `JOIN requested_doc`.
- Match manufacturer có thể dựa vào `products.manufacturer` hoặc filename policy khi metadata product thiếu/rỗng; không chỉ riêng trường hợp `product_id IS NULL`.

### 31.4. Brand filter

Nếu có brand:

- Match `products.manufacturer` không phân biệt hoa thường.
- Nếu manufacturer thiếu/rỗng, fallback match token brand trong `knowledge_documents.file_name` bằng regex boundary.
- Brand null nghĩa là không giới hạn brand, thường dùng cho all-brand; all-brand warranty hiện chạy nhiều search và dedupe, không có global rerank.

### 31.5. Vector branch

Vector branch:

- Tính similarity từ cosine distance `<=>`.
- Xếp hạng gần nhất.
- Lấy candidate pool `max(top_k * 4, 20)`.

### 31.6. FTS branch

FTS branch:

- Dùng `ts_rank_cd` trên `fts_vec`.
- Dùng `plainto_tsquery('simple', query_text)`.
- Cộng bonus `1.5` nếu row match exact pattern.
- Lọc score > 0.
- Cũng lấy tối đa candidate pool.

### 31.7. RRF

RRF score:

```text
vector_weight / (RRF_K + vector_rank)
+ fts_weight / (RRF_K + fts_rank)
```

Hiện tại:

- `RRF_K = 60`.
- Default `vector_weight = 1.0`.
- Default `fts_weight = 0.8`.

Sau merge, SQL sắp xếp theo RRF score rồi vector similarity và áp dụng `LIMIT top_k`. **Sau khi SQL đã cắt top-K**, Python mới áp dụng `MIN_SIMILARITY`; hệ thống không bù thêm row phía sau nếu row trong top-K bị loại. Vì vậy kết quả MCP có thể ít hơn `top_k`.

### 31.8. Similarity threshold

Với search không có exact keyword:

- Row có vector similarity thấp hơn `MIN_SIMILARITY = 0.65` bị loại ở Python sau SQL limit.

Với exact keyword:

- Row matching keyword vẫn có thể được giữ dù vector similarity thấp hơn threshold, vì keyword là bằng chứng trực tiếp.

### 31.9. Output search row

Mỗi row trả về các trường:

- `chunk_id`.
- `document_id`.
- `chunk_index`.
- `content`.
- `metadata`.
- `file_name`.
- `page_number`.
- `section_title`.
- `similarity_score`.
- `rrf_score`.

Đây là dữ liệu đầu vào để MCP tool tạo model output và workflow thu citation.

---

## 32. Bước 12 — Các MCP tool khác

### 32.1. Manual retrieval

Luồng chung:

```text
search_user_manuals
  → xác định product model nếu có
  → Hybrid Search `doc_type=manual`
  → lọc similarity
  → trả content + metadata
```

Nếu lần đầu không có kết quả, workflow có thể thử một lần nữa với query cốt lõi, nhưng không lặp y hệt args và giữ nguyên model/error code/brand đã biết.

### 32.2. Error code retrieval

```text
lookup_error_code
  → chuẩn hóa mã lỗi
  → tìm tài liệu error/manual
  → tách cause/steps/safety nếu có
  → trả evidence cho LLM
```

`extract_structured_error_guidance()` có thể phân loại dòng thành:

- Cause.
- Steps.
- Safety notes.

### 32.3. Support ticket proposal

```text
propose_support_ticket
  → tạo subject/description proposal
  → phát suggested_action
  → không insert support_tickets
```

---

## 33. Bước 13 — Tool result quay lại Agent

Sau khi MCP tool hoàn thành:

1. Workflow nhận result.
2. Thu citation từ item có metadata nguồn, dedupe và giới hạn tối đa 50.
3. Thu safety note và suggested action.
4. Ghi `mcp_tool_logs` dạng `{tool, status}`; args không được lưu trong trường này.
5. Tạo `ToolMessage` với `json.dumps(result)` cho Agent.
6. Nếu LLM còn tool call và chưa vượt giới hạn, tiếp tục vòng tool.
7. Nếu không còn tool call, chuyển sang `respond`.

Metadata citation/safety/action/log được giữ ngoài `messages`; chỉ phần JSON nằm trong `ToolMessage` là dữ liệu LLM đọc ở lượt sau. Với warranty prefetch, cặp prefetch chỉ được đưa vào `call_messages` của lượt đầu và không tự trở thành state message cho lượt kế.

Giới hạn:

- `MAX_TOOL_ROUNDS = 5`; tool call phát ở lượt thứ 5 không được chạy.
- `MAX_TOOL_LOGS = 20`.
- `TOOL_TIMEOUT_SECONDS = 10`.

Tool error phải được phân biệt với empty result:

- Empty result: không tìm thấy evidence phù hợp.
- Tool error: retrieval/provider/system failure; tool executor ghi status `error` và đặt `mcp_tool_error`.

Invariant mong muốn là không diễn giải tool error thành “không có tài liệu”, nhưng implementation hiện có ngoại lệ: nếu đồng thời có `suggested_action` hợp lệ mà không có citation, `respond` vẫn có thể chọn `NO_SOURCE_RESPONSE`.

---

## 34. Bước 14 — LLM tạo câu trả lời grounded

Ở lượt gọi model, message list thực tế là:

1. `SystemMessage` từ `_build_system_instruction()`.
2. History `user/assistant` đổi thành `HumanMessage/AIMessage`.
3. `HumanMessage` của current query.
4. `AIMessage` chứa tool call nếu có.
5. `ToolMessage` chứa JSON result của tool.
6. Tool definitions: tên, mô tả và JSON input schema được bind cho model.

LLM **không** nhận riêng `metadata.citations`, `safety_warning`, `mcp_tool_logs` hoặc citation event SSE. Citation được workflow thu thập độc lập từ kết quả tool để hiển thị/lưu DB; có citation badge không chứng minh từng claim trong text đã được hậu kiểm.

LLM phải:

- Trả lời bằng evidence có trong `ToolMessage`.
- Nêu rõ phần chưa có bằng chứng.
- Không tự tạo citation.
- Không đưa tên tool, args, log hoặc kế hoạch trung gian.
- Tách kết quả theo hãng khi all-brand.
- Gắn document/page/section cho nhóm thông tin.
- Đặt safety warning trước thao tác nguy hiểm.
- Không hướng dẫn sửa bên trong hoặc vô hiệu hóa bảo vệ.
- Chỉ gợi ý Ticket khi cần hỗ trợ thêm.

Sau graph, `respond` còn kiểm tra output: text rỗng hoặc tool call chưa giải quyết → `LLM_ERROR`; không có citation event hợp lệ → thay text bằng `NO_SOURCE_RESPONSE`, trừ nhánh tool error không có proposal thì báo `MCP_TOOL_ERROR`.

### 34.1. Exclusion khác recommendation

Khi user hỏi “những trường hợp không được bảo hành”, câu trả lời chỉ nên gồm điều khoản như:

- `không bao gồm`.
- `không áp dụng`.
- `không được bảo hành`.
- `không thuộc điều kiện bảo hành`.

Không tự coi các nội dung sau là exclusion nếu tài liệu chỉ nêu như hướng dẫn sử dụng:

- Nên dùng màn hình OLED cho nội dung động.
- Không nên hiển thị nội dung tĩnh quá lâu.
- Phí dịch vụ.
- Điều kiện kỹ thuật viên tiếp cận.
- Khuyến nghị bảo trì.

Các nội dung này có thể quan trọng trong câu hỏi khác, nhưng không được chuyển thành “trường hợp bị từ chối bảo hành” nếu tài liệu không nói như vậy.

---

## 35. Bước 15 — AI Service phát SSE

Các event chính:

### `citation`

Được phát khi Agent đã thu được source metadata.

```text
event: citation
data: {"citations":[...]}
```

Citation có thể chứa:

```json
{
  "file_name": "LG.docx",
  "page_number": 1,
  "doc_type": "warranty_policy",
  "section_title": "Điều khoản bảo hành",
  "snippet": "..."
}
```

Citation được tạo từ metadata của kết quả tool qua `indexed_source()`/schema validation; không lấy tên file hoặc trang mặc định để bù cho một source thiếu metadata. Vì vậy citation hiển thị là bằng chứng rằng tool có source metadata hợp lệ, không phải hậu kiểm độc lập rằng mọi claim trong text đều được source hỗ trợ.

### `safety_warning`

```text
event: safety_warning
data: {"safety_warning":"..."}
```

### `suggested_action`

Với trusted Backend, AI Service có thể phát proposal Ticket. Backend giữ lại metadata để lưu sau khi assistant message hoàn tất.

### `mcp_tool_logs`

Chỉ trusted Backend nhận event này. Log phục vụ ticket/debug, không gửi trực tiếp cho user cuối.

### `token`

Đây là chunk của **final answer sau khi graph đã chạy xong**, không phải token stream xuyên suốt reasoning/retrieval. `HAgentService.stream()` thu thập các vòng LLM/tool, chỉ lấy output của node `respond`, rồi mới yield các chunk cuối. Frontend không nhận intermediate tool call, `ToolMessage` hoặc reasoning. Trong AI stream hiện tại, thứ tự chính là: các final `token` chunk → metadata (`citation`, `safety_warning`, `suggested_action`, `mcp_tool_logs` theo trusted policy) → `timing` → `done`. Vì vậy citation/warning không đến trước token như một số sơ đồ streaming thông thường.

Mỗi chunk được bọc:

```json
{
  "content": "...",
  "token": "..."
}
```

Do đó thời gian tới token đầu bao gồm preflight/guard, embedding, retrieval, các vòng tool call và final LLM call. `ttft` hiện là thời gian tới chunk đầu tiên do AI Service phát, không phải token đầu tiên provider phát.

### `timing`

```json
{
  "ttft": 1234.5,
  "stream_total": 4567.8,
  "token_count": 100
}
```

Đây là telemetry AI; Backend không relay như event UI chính. Tương tự, `mcp_tool_logs` phục vụ trusted persistence/debug, không hiển thị trực tiếp cho user.

### `done`

AI Service phát `done` khi generator hoàn tất. Backend vẫn chưa phát `done` xuống Frontend cho đến khi assistant message được lưu thành công. EOF không có `done` phải được coi là stream lỗi hoặc lượt chưa hoàn tất, không phải thành công.

---

## 36. Bước 16 — Backend relay, tích lũy và lưu assistant message

File: `backend/src/modules/chat/chat.service.ts`.

`relayAiStream()` parse từng SSE frame.

### 36.1. `token`

- Lấy `data.content` hoặc `data.token`.
- Nối vào `accumulatedContent`.
- Forward frame về Frontend.

### 36.2. `citation`

- Thay citations hiện tại bằng danh sách citation mới.
- Forward event về Frontend.

### 36.3. `safety_warning`

- Giữ `safetyWarning`.
- Forward event về Frontend.

### 36.4. `suggested_action`

- Giữ metadata, chưa lưu ngay.
- Backend chuẩn hóa action trước khi persist.

### 36.5. `mcp_tool_logs`

- Normalize tool logs.
- Lưu cùng assistant message nếu có.

### 36.6. `error`

- Đánh dấu `hasError`.
- Forward error.
- Kết thúc response.
- Không lưu assistant message như câu trả lời hoàn chỉnh.

### 36.7. `done`

Khi nhận `done`:

1. Gọi `saveAssistantMessage()`.
2. Insert assistant message trong transaction.
3. Lưu content tích lũy.
4. Lưu citations.
5. Lưu safety warning.
6. Chuẩn hóa suggested action.
7. Lưu tool logs.
8. Nếu action là `create_ticket`, tạo `proposal_id` từ assistant message id.
9. Update `chat_conversations.updated_at`.
10. Nếu có suggested action sau normalization, phát lại action đã có `proposal_id`.
11. Phát `event: done` về Frontend.
12. Kết thúc response.

Nếu save thất bại:

```text
event: error
data: {"message":"Lưu tin nhắn thất bại"}
```

Không phát `done` thành công.

---

## 37. Vòng đời SSE đầy đủ

```mermaid
stateDiagram-v2
    [*] --> Headers: conversation hợp lệ
    Headers --> ConversationMeta: conversation mới
    Headers --> SavingUser: conversation cũ
    ConversationMeta --> SavingUser
    SavingUser --> CallingAI
    CallingAI --> AIWorking: preflight/graph/retrieval/tool calls
    AIWorking --> FinalOutput: graph hoàn tất
    FinalOutput --> Token: final answer chunks
    Token --> Token: relay final chunks
    Token --> Metadata: citation/warning/logs
    Metadata --> Timing: timing
    Timing --> Persisting: AI done
    Persisting --> SuggestedAction: proposal đã persist
    SuggestedAction --> SavingAssistant
    Persisting --> SavingAssistant: không có proposal
    SavingAssistant --> ClientDone: DB save thành công
    SavingAssistant --> Error: DB save thất bại
    CallingAI --> Error: upstream hoặc AI event lỗi
    ClientDone --> [*]
    Error --> [*]
```

---

## 38. Frontend render câu trả lời

Frontend nhận:

- `conversation_meta` để cập nhật conversation id.
- `citation` để render citation badges/source list.
- `token` để render các chunk của final answer; đây là deferred output sau khi graph/tool-calling hoàn tất, không phải token stream trong lúc retrieval.
- `safety_warning` để render cảnh báo.
- `suggested_action` để render Ticket card.
- `done` để kết thúc trạng thái loading và coi message đã hoàn tất.
- `error` để hiển thị lỗi và cho phép retry.

Frontend không nên coi việc nhận token đầu tiên là câu trả lời đã lưu. Chỉ event `done` do Backend phát sau DB save mới xác nhận lượt chat hoàn tất.

---

# PHẦN C — CÁC NHÁNH NGHIỆP VỤ

## 39. Câu hỏi mã lỗi

Ví dụ:

```text
Máy giặt báo lỗi OE, tôi cần làm gì?
```

Luồng:

1. Backend lưu message/history.
2. Agent nhận diện `OE` là mã lỗi cụ thể.
3. System instruction ưu tiên `lookup_error_code`.
4. Tool tìm trong tài liệu đã index.
5. Evidence được trả về có thể gồm nguyên nhân, bước xử lý và safety note.
6. Agent tạo câu trả lời theo thứ tự.
7. Safety warning được phát riêng nếu có.
8. Citation được lưu cùng assistant message.

Không được:

- Đưa cả câu dài vào field `error_code`.
- Tự suy đoán mã lỗi nếu user chỉ mô tả triệu chứng.
- Lấy hướng dẫn từ model gần giống nếu tài liệu không khớp model.

## 40. Câu hỏi triệu chứng

Ví dụ:

```text
Máy giặt không khởi động.
```

Luồng:

1. Không có mã lỗi cụ thể.
2. Agent gọi `search_user_manuals`.
3. Query giữ triệu chứng và loại thiết bị.
4. Search có thể dùng model nếu user cung cấp chính xác.
5. Nếu không có evidence, Agent nói rõ chưa tìm thấy nguồn và có thể hỏi thêm dữ liệu.
6. Không cần tự động chuyển thành Ticket nếu chưa đủ thông tin; có thể đề xuất theo policy.

## 41. Câu hỏi warranty theo brand

Ví dụ:

```text
LG có bảo hành lỗi này không?
```

Luồng:

1. Warranty guard bắt buộc gọi `check_warranty_policy`.
2. `brand_scope` trả `LG`.
3. Query không dùng policy của Philips/Sony.
4. Nếu có product model hiện tại, model được dùng đúng phạm vi.
5. Exclusion keyword được truy vấn exact nếu user hỏi “không được bảo hành”.
6. Citation chỉ nên đến từ nguồn LG phù hợp.

## 42. Câu hỏi all-brand

Ví dụ:

```text
Những trường hợp không được bảo hành của các hãng?
```

Luồng:

1. `is_all_brands_query()` nhận diện phạm vi all-brand.
2. Brand filter để `NULL`.
3. Product model từ history bị loại nếu không thuộc query hiện tại.
4. Search trên warranty corpus toàn bộ.
5. Evidence từ nhiều file được giữ lại.
6. LLM trả lời tách section theo hãng/document.
7. Citation hiển thị từng file/page/section.

Không được:

- Chọn duy nhất LG chỉ vì history trước đó có LG.
- Dùng policy LG để kết luận cho Philips.
- Hiểu `các hãng LG` giống `tất cả hãng bao gồm LG` nếu query không thể hiện all-brand marker rõ ràng.

## 43. Không tìm thấy evidence và text thật gửi cho user

Empty result không đồng nghĩa tool lỗi, và không phải lúc nào LLM cũng tự viết câu “chưa tìm thấy”. Các nhánh runtime cần phân biệt:

| Trạng thái | Hành vi hiện tại |
|---|---|
| Preflight match | Trả câu cố định; không gọi LLM/retrieval, thường không có citation |
| Tool empty, không có `mcp_tool_error` | LLM có thể hỏi thêm hoặc trả lời thiếu nguồn; `respond` sẽ thay bằng `NO_SOURCE_RESPONSE` nếu không có citation event hợp lệ |
| Tool error, không có proposal hợp lệ | Kết thúc bằng lỗi `MCP_TOOL_ERROR`, không nên diễn giải thành empty |
| Tool error + proposal hợp lệ nhưng không citation | Code hiện tại vẫn có thể rơi vào `NO_SOURCE_RESPONSE`; đây là gap cần theo dõi |
| Có evidence nhưng citation metadata không hợp lệ | Có thể bị coi như không có source vì event citation không qua validation |

`NO_SOURCE_RESPONSE` hiện là:

> “Tôi không tìm thấy thông tin phù hợp trong tài liệu hỗ trợ. Bạn có thể tạo phiếu hỗ trợ để được trợ giúp thêm.”

Khi debug, kiểm tra raw ToolMessage/result, `mcp_tool_error`, citation validation và output sau `respond`; không suy ra từ text UI rằng LLM đã tự chọn wording đó.

## 44. Gợi ý tạo Ticket

Luồng:

```mermaid
sequenceDiagram
    actor User
    participant AI as AI Agent
    participant BE as Backend
    participant DB as PostgreSQL
    participant FE as Frontend
    participant CB as AI internal callback

    AI->>BE: suggested_action trong stream nội bộ
    BE->>DB: Lưu assistant proposal + proposal_id
    BE-->>FE: suggested_action sau khi persist
    FE->>User: Hiển thị card xác nhận
    User->>FE: Bấm gửi phiếu
    FE->>BE: POST /api/v1/tickets/confirm
    BE->>DB: Tạo/lấy TicketConfirmation + payload hash
    BE->>CB: Dispatch confirmation_id có secret
    CB->>BE: Callback thực thi confirmation
    BE->>DB: INSERT support_tickets trong transaction
    DB-->>BE: ticket code
    BE-->>FE: Ticket đã tạo
```

Agent không gọi execution tool trực tiếp. Sau khi user xác nhận, Backend dispatch internal callback được xác thực; callback mới thực thi việc tạo Ticket. Cần phân biệt các lỗi: proposal chưa persist nên không có card; confirmation replay/payload conflict; dispatch hoặc callback secret không hợp lệ; execution unavailable.

---

# PHẦN D — LỖI VÀ DEBUG

## 45. Bảng lỗi theo tầng

| Tầng | Triệu chứng | Nguyên nhân thường gặp | Kiểm tra |
|---|---|---|---|
| Frontend | Không nhận token | API URL/SSE client lỗi | Browser Network, console |
| Nginx | `502 Bad Gateway` | Upstream không lắng nghe hoặc container restart | `docker compose logs gateway` |
| Backend | HTTP 200 rồi SSE `error` | AI Service không reachable hoặc upstream non-2xx sau khi stream mở | Raw SSE + `docker compose logs backend` |
| Backend | `404/403` trước stream | Conversation sai hoặc không thuộc user | Ownership query |
| AI API non-stream | `429/502/504` JSON | Provider lỗi, timeout hoặc upstream failure trước stream | AI logs, error code |
| AI API stream | `event: error` | Provider/graph/tool error sau khi route đã mở | Raw SSE + AI logs |
| Agent | Không gọi tool | Preflight/guard/prompt/tool-call sai | Graph metadata, trace/log có kiểm soát |
| MCP | Empty result | Filter sai, document chưa embedding, similarity thấp | Tool args + DB chunks |
| MCP | Tool error | DB/provider/timeout | AI logs; `mcp_tool_logs` có thể không persist nếu graph fail trước `respond` |
| DB retrieval | Không có chunk | `embedding IS NULL`, sai doc_type/model/brand | SQL kiểm tra |
| Ingestion | Document stuck processing | Worker/stream restart hoặc task mất | Document status + logs |
| Ingestion | Document failed | Parse/provider/vector validation lỗi | `error_message` |
| Persistence | Có token nhưng không có message | Lưu assistant thất bại hoặc client disconnect trước done | Backend logs + DB |

## 46. Debug Nginx 502

Theo thứ tự:

```powershell
docker compose ps
docker compose logs --tail=200 gateway
docker compose logs --tail=200 backend
docker inspect smart-cs-backend
docker inspect smart-cs-postgres
```

Kiểm tra:

1. Gateway có đang chạy không?
2. Backend có `healthy` không?
3. Backend có log `Nest application successfully started` không?
4. Backend có log `getaddrinfo ENOTFOUND postgres` không?
5. Backend có lắng nghe cổng 3000 trong container không?
6. PostgreSQL có `healthy` không?
7. Gọi health qua gateway:

```powershell
Invoke-WebRequest http://127.0.0.1:8080/api/v1/health
```

Nếu container backend `running` nhưng health `unhealthy` và log có “application exited”, container còn sống chỉ vì dev watcher; cần restart Backend sau khi dependency healthy.

## 47. Debug ingestion không hoàn tất

### 47.1. Kiểm tra document

```sql
SELECT
  id,
  file_name,
  status,
  progress,
  error_message,
  updated_at
FROM knowledge_documents
WHERE id = :document_id;
```

### 47.2. Kiểm tra chunk

```sql
SELECT
  COUNT(*) AS total_chunks,
  COUNT(*) FILTER (WHERE embedding IS NULL) AS missing_embeddings
FROM document_chunks
WHERE document_id = :document_id;
```

### 47.3. Diễn giải

| Document | Chunks | Diễn giải |
|---|---|---|
| `pending`, 0 | 0 | Worker chưa bắt đầu hoặc upload mới |
| `processing`, 20 | nhiều, tất cả NULL | Parse/chunk xong, chưa embedding |
| `processing`, 50 | một phần NULL | Worker đang chạy hoặc bị gián đoạn |
| `completed`, 100 | `total_chunks > 0`, `missing_embeddings = 0` | Readiness mong muốn; vẫn xác nhận bằng SQL |
| `completed`, 100 | `total_chunks = 0` | Worker có thể đã phát completed vì không còn pending; **chưa có dữ liệu retrieval** |
| `processing` hoặc `failed` | có vector đã commit | Hybrid Search vẫn có thể thấy chunk vì chỉ lọc `embedding IS NOT NULL`; status chưa phải SQL gate |
| `failed` | có thể đã bị cleanup | Đọc `error_message` và kiểm tra chunk còn lại |
| `failed` + chunk còn lại | Cleanup chưa hoàn tất hoặc thao tác concurrent | Cần kiểm tra log/DB |

### 47.4. Kiểm tra SSE ingestion

```powershell
$adminJwt = '<admin-jwt>'
$documentId = '<document-uuid>'
curl.exe -N -H "Authorization: Bearer $adminJwt" -H "Accept: text/event-stream" "http://127.0.0.1:8080/api/v1/documents/$documentId/progress-stream"
```

Có thể chỉ nhận event replay cuối nếu kết nối muộn; không yêu cầu luôn thấy đủ `started`, `progress`, `completed`. Đối chiếu thêm:

```powershell
Invoke-WebRequest -Headers @{Authorization="Bearer $adminJwt"} "http://127.0.0.1:8080/api/v1/documents/$documentId/status"
```

SSE error dùng field `error`; REST/status/UI dùng `errorMessage`. Khi stream kết thúc sớm, tách ba ca: stream mất nhưng worker còn chạy, worker đã phát lỗi và còn chunk, hoặc AI restart làm mất task. Kiểm tra `missing_embeddings`, `knowledge_documents.status`, Backend/AI logs và trạng thái process; không kết luận chỉ từ UI.

## 48. Debug câu trả lời không có nguồn

Theo thứ tự:

1. Kiểm tra `status/progress` để biết lifecycle, nhưng không coi `completed` là retrieval gate.
2. Chạy COUNT `total_chunks` và `missing_embeddings`; readiness mong muốn là `total_chunks > 0` và `missing_embeddings = 0`.
3. Nhớ Hybrid Search thực tế chỉ lọc `embedding IS NOT NULL`; chunk của document `processing/failed` vẫn có thể xuất hiện nếu còn vector.
4. Kiểm tra `doc_type` thực tế của tool (`manual`; error-code không đặt doc_type).
5. Kiểm tra `metadata.product_model`.
6. Kiểm tra brand/manufacturer/file name và fallback general.
7. Kiểm tra query có bị scope sai do history không.
8. Kiểm tra `exact_keyword` với warranty exclusion; đây là hard filter.
9. Kiểm tra RRF/SQL `LIMIT top_k` trước Python similarity threshold; kết quả không được refill sau khi loại.
10. Kiểm tra preflight/guard có trả trực tiếp hoặc ép tool không.
11. Kiểm tra raw ToolMessage JSON: model chỉ đọc phần này, không đọc citation metadata SSE riêng.
12. Kiểm tra tool status `no_result` hay `error`; sau SSE 200, lỗi thường là raw SSE `event: error`, không phải HTTP 503.
13. Kiểm tra citation validation/relay và output `respond`; citation badge không chứng minh từng claim.

Một câu trả lời không citation có thể do:

- Preflight trả câu cố định.
- Không có chunk phù hợp hoặc tool trả empty.
- Tool lỗi; nếu không có proposal hợp lệ sẽ thành `MCP_TOOL_ERROR`.
- Evidence bị filter bởi brand/model/exact keyword/similarity.
- SQL top-K đã cắt row trước Python threshold.
- Agent chưa gọi đúng tool hoặc đạt `MAX_TOOL_ROUNDS`.
- Citation metadata không qua schema validation hoặc mất trong relay.
- LLM không sử dụng evidence dù evidence đã có — cần kiểm tra chính xác ToolMessage và system instruction/grounding.

---

# PHẦN E — API VÀ CODE REFERENCE

## 49. Endpoint reference

### Chat

| Method | Endpoint | Service | Mục đích |
|---|---|---|---|
| `POST` | `/api/v1/chat/stream` | Backend | User chat SSE |
| `POST` | `/api/v1/chat/stream` | AI Service nội bộ | Agent stream SSE |
| `POST` | `/api/v1/chat` | AI Service | Non-streaming chat |

### Documents

| Method | Endpoint | Service | Mục đích |
|---|---|---|---|
| `POST` | `/api/v1/documents/upload` | Backend | Admin upload |
| `GET` | `/api/v1/documents` | Backend | Danh sách tài liệu |
| `GET` | `/api/v1/documents/:id/status` | Backend | Trạng thái ingestion |
| `GET` | `/api/v1/documents/:id/progress-stream` | Backend | Frontend nhận progress SSE |
| `DELETE` | `/api/v1/documents/:id` | Backend | Xóa document/chunk/file |
| `POST` | `/api/v1/ingest/trigger` | AI Service | Trigger worker embedding |
| `GET` | `/api/v1/ingest/stream/:id` | AI Service | AI progress SSE |
| `POST` | `/api/v1/ingest` | AI Service | Direct chunk embedding |

### Ticket

| Method | Endpoint | Mục đích |
|---|---|---|
| `POST` | `/api/v1/tickets/confirm` | User xác nhận tạo Ticket |
| `GET` | `/api/v1/tickets` | Admin/user xem Ticket theo quyền |
| `PATCH` | `/api/v1/tickets/:id/status` | Admin đổi status |
| `GET/POST` | `/api/v1/tickets/:id/messages` | Ticket thread |

## 50. Code map

| Vùng | File | Vai trò |
|---|---|---|
| Chat controller | `backend/src/modules/chat/chat.controller.ts` | Auth, SSE headers, conversation boundary |
| Chat service | `backend/src/modules/chat/chat.service.ts` | History, AI fetch, SSE relay, assistant persistence |
| SSE parser | `backend/src/common/sse.ts` | Tách frame theo ranh giới SSE |
| Document controller | `backend/src/modules/documents/documents.controller.ts` | Upload/status/progress/delete API |
| Document service | `backend/src/modules/documents/documents.service.ts` | Parse/chunk/raw save/trigger/progress/cleanup |
| Parser | `backend/src/modules/documents/document-parser.service.ts` | PDF/DOCX → ParsedPage[] |
| Chunker | `backend/src/modules/documents/chunking.service.ts` | Semantic sections/chunks/metadata |
| AI chat API | `ai-service/app/api/chat.py` | Agent stream → SSE |
| AI ingest API | `ai-service/app/api/ingest.py` | Trigger/direct ingest/progress SSE |
| Ingest worker | `ai-service/app/core/ingest_service.py` | Batch embedding, validation, progress |
| Hybrid Search | `ai-service/app/core/hybrid_search.py` | pgvector + FTS + RRF |
| Graph workflow | `ai-service/app/services/agents/graph/workflow.py` | Context, routing, tools, retries, grounding |
| Brand routing | `ai-service/app/mcp/tools/brands.py` | Normalize/recognize brand scope |
| Warranty tool | `ai-service/app/mcp/tools/check_warranty_policy.py` | Warranty filters/exclusions/citations |
| Sources | `ai-service/app/mcp/tools/sources.py` | Chuẩn hóa source metadata |
| Preflight | `ai-service/app/services/agents/preflight.py` | Fixed answers trước graph |
| Provider retry | `ai-service/app/services/agents/provider_retry.py` | Retry/fallback/Retry-After |
| Agent service | `ai-service/app/services/agents/h_agent.py` | Agent facade/final response/citations |
| Database entity/DDL | `backend/src/entities/document-chunk.entity.ts`, `docs/database/schema.sql` | Vector dimension, FK, index thực tế |
| Database reference | `docs/database/ERD.md` | Sơ đồ tham khảo; có thể stale so với entity/DDL |
| Runtime | `docker-compose.yml` | Service dependency/healthcheck/network |

## 51. Test reference

Các test quan trọng:

- `ai-service/tests/test_mcp_tools.py`
  - Warranty scope.
  - Exclusion keyword.
  - Citation.
  - Brand isolation.
- `ai-service/tests/test_chat_reliability.py`
  - Warranty prefetch.
  - History contamination.
  - Provider failure.
  - Tool retry.
  - All-brand scope.
- `backend/src/modules/chat/chat.controller.spec.ts`
  - SSE chat controller.
  - Disconnect/abort.
- `backend/src/modules/documents/documents.service.spec.ts`
  - Raw chunk save.
  - Trigger ingest.
  - Progress completion.
  - Trigger failure.
  - Progress stream failure.
- `backend/src/modules/documents/document-parser.service.spec.ts`
  - PDF/DOCX parse.
  - Empty/scanned document.
- `backend/src/modules/documents/chunking.service.spec.ts`
  - Section detection.
  - Chunk size/overlap.
  - Metadata.

---

# PHẦN F — GIỚI HẠN VÀ QUYẾT ĐỊNH KIẾN TRÚC

## 52. Giới hạn ingestion

- Không có OCR cho scanned PDF.
- DOCX được coi là một page logic duy nhất.
- Background task không durable; restart AI Service có thể làm mất task đang chạy.
- Không có Redis/BullMQ.
- Không có retry tự động toàn bộ ingestion sau provider failure.
- Provider hiện hành cần kiểm tra từ `EMBEDDING_PROVIDER` (`shopaikey`, `ollama`, `local`); `local` là embedding giả lập cho test/CI.
- `INGEST_BATCH_SIZE` mặc định `32` áp dụng cho cả trigger worker và direct ingest.
- Embedding schema/validator cố định 768. Đổi model/provider không chỉ là re-embed: provider mới phải phát cùng không gian embedding và 768 chiều; nếu đổi dimension phải migrate validator, cột/index và re-embed toàn corpus cùng query.
- Hai model cùng 768 chiều vẫn không dùng chung vector nếu khác không gian/model. Khi debug kiểm tra provider/model thực tế và `EMBEDDING_API_KEY` (hoặc `OTHER_API_KEY` khi dùng fallback) nếu dùng provider `shopaikey`.
- Progress broadcaster giữ state trong memory và giới hạn latest-state cache.
- Commit theo batch làm cho trạng thái partial embedding có thể tồn tại trong thời gian xử lý.
- Cleanup lỗi cần kiểm tra thủ công.

## 53. Giới hạn retrieval

- Hybrid Search chỉ xem chunk có `embedding IS NOT NULL`.
- `top_k = 1000` cho all-brand hiện là giới hạn lớn nhưng vẫn là giới hạn.
- Một corpus cực lớn có thể cần cơ chế enumerate document trước rồi search theo từng document/brand.
- Product model inference dựa trên regex có thể nhận nhầm mã gần giống.
- Brand chưa có alias phụ thuộc pattern nhận diện trong query và file name/manufacturer.
- Citation phụ thuộc metadata được tạo từ ingestion.
- Không có hậu kiểm bắt buộc độc lập để kiểm chứng mọi claim của LLM; citation badge chỉ chứng minh tool có metadata source hợp lệ, không chứng minh từng claim đã được đối chiếu.

## 54. Giới hạn streaming

- Client có thể nhận một phần token nhưng assistant message chưa được lưu nếu disconnect trước `done`.
- Nginx, Backend, AI Service và provider đều có thể tạo delay khác nhau.
- Event SSE phải được parse theo frame; không được giả định mỗi network chunk là một event.
- Nếu Backend chết sau khi AI đã phát xong nhưng trước khi save, client và DB có thể không đồng nhất.

## 55. Các invariant cần bảo vệ khi sửa code

Khi thay đổi hệ thống, phải giữ các invariant sau:

1. Không trả citation không có source thật.
2. Không dùng tài liệu hãng A làm chính sách hãng B.
3. Không để history model thu hẹp một query all-brand hiện tại.
4. Không để LLM tool call đổi explicit brand scope.
5. Không coi recommendation/fee/service condition là warranty exclusion nếu nguồn không nói vậy.
6. Không phát thành công `done` trước khi assistant message được lưu.
7. Không để embedding sai số lượng hoặc sai dimension vào database.
8. Readiness mong muốn phải có `total_chunks > 0` và `missing_embeddings = 0`; đừng coi `completed/100` là SQL gate vì Hybrid Search hiện chỉ lọc `embedding IS NOT NULL`.
9. Không để lỗi tool bị diễn giải thành “không có tài liệu”; ghi nhận ngoại lệ hiện tại khi proposal hợp lệ đi cùng thiếu citation.
10. Không để AI tự tạo Ticket trước khi user xác nhận.
11. Không mở SSE chat trước khi conversation ownership đã được kiểm tra.
12. Không giữ transaction DB trong toàn bộ thời gian chờ LLM stream.

---

## 56. Tóm tắt ngắn gọn

### Khi ingestion

```text
Admin upload
  → Backend tạo knowledge_documents = pending
  → processDocumentAsync
  → status = processing, progress = 10
  → parse PDF/DOCX
  → clean text
  → semantic chunking + metadata
  → lưu document_chunks.embedding = NULL
  → progress = 20
  → POST AI /ingest/trigger
  → worker lấy pending chunks
  → embed từng batch 32
  → validate count + 768 dimensions
  → commit vector từng batch
  → phát progress SSE
  → completed = progress 100
```

### Khi user hỏi

```text
Frontend gửi query
  → Backend JWT/ownership
  → tạo hoặc lấy conversation
  → lưu user message
  → lấy tối đa 9 history messages
  → gọi AI Service
  → LangGraph chuẩn bị context
  → preflight cố định hoặc LLM tool-calling có guard/prefetch
  → gọi MCP tool
  → embedding query
  → pgvector + FTS + RRF
  → lấy evidence/citation
  → ToolMessage vào Agent
  → các vòng tool hoàn tất rồi LLM tạo final answer
  → AI mới phát final chunks/metadata/timing/done
  → Backend relay và tích lũy
  → lưu assistant message
  → Backend phát done
  → Frontend hoàn tất render
```

Đây là ranh giới quan trọng nhất:

```text
Ingestion tạo ra bằng chứng có thể tìm thấy.
Retrieval chọn bằng chứng phù hợp.
Agent/LLM diễn giải bằng chứng.
Backend chịu trách nhiệm lưu và xác nhận hoàn tất.
Frontend chỉ hiển thị stream và metadata đã được kiểm soát.
```

## 57. Backend-published Document Catalog

The catalog is an operational metadata snapshot, not an evidence store. After a successful document completion/failure/deletion or product metadata mutation, Backend schedules a serialized background refresh. The refresh executes one aggregate SQL statement over the complete corpus:

- `knowledge_documents` is the authoritative document set; deleted documents disappear because they are physically removed.
- `products.model_code`, `products.manufacturer`, and `products.category` are preferred metadata. An explicit chunk-metadata fallback is used only when exactly one nonblank value exists.
- Chunk counts use `COUNT(document_chunks.id)` and `COUNT(document_chunks.id) FILTER (WHERE document_chunks.embedding IS NOT NULL)` in grouped subqueries, so zero-chunk documents survive the `LEFT JOIN` and duplicate joins cannot inflate counts.
- `retrieval_ready` is true only when `status = completed`, `total_chunks > 0`, and `indexed_chunks = total_chunks`. Pending, processing, failed, empty, incomplete, and deleted documents are never ready evidence.
- Section titles are distinct, nonblank JSONB metadata values. No chunk/PDF/DOCX content is selected.

The snapshot version is `txid:<PostgreSQL transaction id>` allocated with a transaction-scoped advisory lock in the same aggregate query. This keeps versions comparable across Backend restarts for the supported Compose topology of one Backend publisher and one AI worker. A future multi-worker AI deployment needs a shared cache/fan-out mechanism; the current in-process cache is intentionally not presented as cross-worker state.

Backend publishes the fully validated snapshot to the authenticated internal AI route `PUT /api/v1/internal/document-catalog` using the existing `TICKET_DISPATCH_SECRET`. Requests have bounded timeout, payload size, and exponential retry. Only network/timeout, 408, 429, and 5xx failures are retried. Equal accepted content is idempotent, equal-version divergent content is rejected, and older versions never replace a newer cache. A failed publication retains the last successful snapshot. Backend startup schedules reconciliation, while AI startup requests the latest successful Backend snapshot.

AI cache states are explicit: `unavailable` means no valid snapshot has ever been accepted; `empty` means a valid snapshot has zero documents; `fresh` and `stale` describe populated snapshots relative to the freshness TTL. Every chat reads the cache once and receives a bounded `<document_catalog_context>` block containing version, generated time, counts, and metadata candidates. The block explicitly says that metadata is not technical/policy evidence or a citation. Large catalogs are summarized/subsetted; `search_knowledge_sources` searches the complete accepted snapshot.

`search_knowledge_sources` is metadata-only. It can return fuzzy filename/brand candidates and controlled aliases such as `philip -> Philips`, but model matching is case-insensitive exact comparison only. Multiple candidates require clarification. The Agent must still call `search_user_manuals`, `lookup_error_code`, or `check_warranty_policy` for actual evidence before answering. Hybrid retrieval additionally joins `knowledge_documents` and requires `status = completed`, so catalog metadata can never authorize or substitute for evidence.

### Catalog troubleshooting

```text
GET Backend /api/v1/internal/document-catalog/status
  Authorization: Bearer $TICKET_DISPATCH_SECRET
  -> safe state/version/generated_at/counts/error class/retry attempt only

GET Backend /api/v1/internal/document-catalog
  Authorization: Bearer $TICKET_DISPATCH_SECRET
  -> latest complete snapshot, or 503 before first successful refresh

PUT AI /api/v1/internal/document-catalog
  Authorization: Bearer $TICKET_DISPATCH_SECRET
  -> 200 applied/already_applied, 409 stale/collision, 422 invalid payload
```

Never log the Bearer secret, the full catalog payload, chunk contents, or customer data. During a manual check, record only the HTTP status/version, the next chat's catalog state/version, and the subsequent evidence MCP tool call.
