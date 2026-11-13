# THIẾT KẾ KIẾN TRÚC & DIAGRAMS (SP2 PART 2) — SMART CS ASSISTANT
## Architecture Design, Entity Relationship Diagram (ERD) & Sequence Diagrams (Tuần 10/11 - 17/11/2026)

---

## 1. SƠ ĐỒ THỰC THỂ LIÊN KẾT (ERD 8 BẢNG HOÀN CHỈNH)

Cơ sở dữ liệu PostgreSQL 16 kết hợp extension `pgvector` và `pg_trgm`, cấu hình khóa ngoại `ON DELETE CASCADE` đảm bảo dọn sạch chunk vector:

```mermaid
erDiagram
    users ||--o{ knowledge_documents : "uploaded_by"
    users ||--o{ chat_conversations : "owns"
    users ||--o{ support_tickets : "submits"
    users ||--o{ ticket_messages : "sends"
    
    products ||--o{ knowledge_documents : "categorizes"
    products ||--o{ chat_conversations : "identifies"
    products ||--o{ support_tickets : "refers"

    knowledge_documents ||--o{ document_chunks : "ON DELETE CASCADE"
    
    chat_conversations ||--o{ chat_messages : "ON DELETE CASCADE"
    chat_conversations ||--o{ support_tickets : "escalates_to"

    support_tickets ||--o{ ticket_messages : "ON DELETE CASCADE"

    users {
        uuid id PK
        varchar email UK
        varchar password_hash
        enum role "admin | user"
        varchar full_name
        timestamp created_at
        timestamp updated_at
    }

    products {
        uuid id PK
        varchar model_code UK
        varchar name
        enum category "washing_machine | air_conditioner | fryer | network_device"
        varchar manufacturer
        text description
        timestamp created_at
        timestamp updated_at
    }

    knowledge_documents {
        uuid id PK
        uuid product_id FK "nullable"
        enum doc_type "manual | guide | faq | safety | warranty_policy | other"
        varchar file_name
        varchar file_path
        enum status "pending | processing | completed | failed"
        int progress
        uuid uploaded_by FK
        text error_message
        timestamp created_at
        timestamp updated_at
    }

    document_chunks {
        uuid id PK
        uuid document_id FK "ON DELETE CASCADE"
        text content
        vector_768 embedding "nullable until embedded"
        tsvector fts "Full Text Search GIN index"
        int chunk_index
        jsonb metadata "product_model, category, doc_type, page_number, file_name, section_title"
        timestamp created_at
    }

    chat_conversations {
        uuid id PK
        uuid user_id FK "ON DELETE CASCADE"
        uuid product_id FK "nullable"
        varchar title "50 ký tự đầu câu hỏi"
        enum status "active | closed"
        timestamp created_at
        timestamp updated_at
    }

    chat_messages {
        uuid id PK
        uuid conversation_id FK "ON DELETE CASCADE"
        enum sender "user | assistant"
        text content
        jsonb citations "file_name, page_number, doc_type, section_title, snippet"
        text safety_warning
        jsonb suggested_action "action: create_ticket, payload: {...}"
        timestamp created_at
    }

    support_tickets {
        uuid id PK
        varchar ticket_code UK
        uuid conversation_id FK "nullable"
        uuid user_id FK "ON DELETE CASCADE"
        uuid product_id FK "nullable"
        varchar product_model "nullable"
        varchar error_code "nullable"
        varchar subject
        text issue_description
        jsonb mcp_tool_logs
        enum status "open | in_progress | closed"
        boolean created_by_ai
        timestamp created_at
        timestamp updated_at
    }

    ticket_messages {
        uuid id PK
        uuid ticket_id FK "ON DELETE CASCADE"
        enum sender "admin | user"
        text content
        timestamp created_at
    }
```

---

## 2. SEQUENCE DIAGRAMS (CÁC LUỒNG TƯƠNG TÁC CỐT LÕI)

### 2.1. Luồng Ingestion Chunk-First & Xóa Sạch Cascade (`DELETE /api/v1/documents/:id`)

```mermaid
sequenceDiagram
    autonumber
    actor Admin as Admin (Frontend)
    participant Nest as Backend (NestJS)
    participant FS as Local Filesystem (./uploads)
    participant DB as PostgreSQL (pgvector)
    participant AI as AI Service (FastAPI)

    %% LUỒNG 1: UPLOAD & INGESTION
    Note over Admin, AI: GIAI ĐOẠN 1: INGESTION CHUNK-FIRST
    Admin->>Nest: POST /api/v1/documents/upload (file, docType, productId)
    Nest->>FS: Lưu file vật lý vào disk ./uploads/<filename>
    Nest->>Nest: Bóc tách văn bản (pdf-parse / mammoth)
    Nest->>Nest: Cắt chunks theo section_title + gắn 6 trường metadata
    Nest->>DB: INSERT knowledge_documents (status: pending, progress: 0)
    Nest->>DB: INSERT document_chunks (embedding: NULL, chunk_index, metadata)
    Nest-->>Admin: HTTP 202 Accepted (document record)

    Nest-)AI: POST /api/v1/ingest/trigger (document_id, total_chunks, metadata)
    activate AI
    AI-->>Nest: HTTP 202 Accepted (stream_url)
    Nest-)Admin: Luồng SSE tiến độ /documents/:id/progress-stream
    
    loop Batch Embedding R^768
        AI->>DB: Lấy chunks có embedding IS NULL
        AI->>AI: Tạo embeddings qua LLM/Embedding Factory
        AI->>DB: UPDATE document_chunks SET embedding = :vector
        AI-)Nest: SSE progress (progress: N%)
        Nest-)Admin: SSE progress (progress: N%)
    end
    AI->>DB: UPDATE knowledge_documents SET status = 'completed', progress = 100
    deactivate AI

    %% LUỒNG 2: XÓA SẠCH CASCADE
    Note over Admin, AI: GIAI ĐOẠN 2: CƠ CHẾ XÓA SẠCH CASCADE
    Admin->>Nest: DELETE /api/v1/documents/:id
    Nest->>DB: SELECT id, file_path FROM knowledge_documents WHERE id = :id
    alt Tài liệu không tồn tại
        Nest-->>Admin: HTTP 404 Not Found
    else Tìm thấy tài liệu
        Nest->>DB: DELETE FROM knowledge_documents WHERE id = :id
        Note over DB: Cơ chế ON DELETE CASCADE tự động xóa<br/>toàn bộ các bản ghi con trong document_chunks
        Nest->>FS: fs.promises.unlink(filePath)
        Note over Nest, FS: Khối try/catch: Ghi log warning nếu file không còn,<br/>tuyệt đối không để crash API
        Nest-->>Admin: HTTP 200 OK / 204 No Content
    end
```

---

### 2.2. Luồng Chat Đa Hội Thoại Streaming SSE & Hybrid Search RRF

```mermaid
sequenceDiagram
    autonumber
    actor User as Khách hàng (Frontend)
    participant Nest as Backend (NestJS)
    participant DB as PostgreSQL (document_chunks, messages)
    participant AI as AI Service (FastAPI)
    participant MCP as MCP Tools / Hybrid Search

    User->>Nest: POST /api/v1/chat/stream { conversation_id, message }
    
    alt conversation_id IS NULL
        Nest->>DB: Tạo chat_conversations mới (title = 50 ký tự đầu của message)
        Nest-->>User: SSE event: conversation_meta { conversation_id, title }
    end

    Nest->>DB: INSERT INTO chat_messages (sender: 'user', content: message)
    DB-->>Nest: Lưu thành công (current_user_message_id)

    Nest->>DB: Lấy tối đa 9 tin nhắn gần nhất (loại trừ current_user_message_id)
    DB-->>Nest: history: list[ChatHistoryMessage] (tối đa 9 msgs, cũ -> mới)

    Nest->>AI: POST /api/v1/chat/stream { conversation_id, history, query: message }
    activate AI
    
    AI->>AI: LangGraph nạp history (<=9) + query (thứ 10) vào [HumanMessage, AIMessage, ...] (max 10)
    AI->>AI: Nhận diện mã lỗi (ví dụ: 'OE') và model thiết bị qua NLU / Query Rewriting

    AI->>MCP: Kích hoạt tool lookup_error_code(error_code='OE', model='...')
    activate MCP
    par Nhánh 1: Full-Text Search (tsvector)
        MCP->>DB: SELECT Top 10 chunks khớp fts @@ to_tsquery('OE')
    and Nhánh 2: Vector Cosine Distance
        MCP->>DB: SELECT Top 10 chunks bằng embedding <=> query_vec
    end
    MCP->>MCP: Reciprocal Rank Fusion: RRF = 1.5/(60+Rank_fts) + 1.0/(60+Rank_vec)
    MCP-->>AI: Kết quả chẩn đoán: cause, steps, safety_notes, source
    deactivate MCP

    AI-)Nest: SSE event: token { content: "Lỗi OE..." }
    Nest-)User: SSE event: token { content: "Lỗi OE..." }

    AI-)Nest: SSE event: citation { citations: [{ file_name, page_number: 18, ... }] }
    Nest-)User: SSE event: citation { citations: [...] }

    AI-)Nest: SSE event: safety_warning { safety_warning: "Ngắt điện trước khi mở van..." }
    Nest-)User: SSE event: safety_warning { safety_warning: "..." }

    alt Khách đã thử các bước mà vẫn lỗi
        AI-)Nest: SSE event: suggested_action { action: "create_ticket", payload: {...} }
        Nest-)User: SSE event: suggested_action { action: "create_ticket", payload: {...} }
    end

    AI-)Nest: SSE event: done { status: "completed" }
    deactivate AI

    critical Bất đồng bộ lưu Assistant Message & phát done
        Nest->>DB: Lưu tin nhắn assistant vào chat_messages (citations, safety, suggested_action)
        Nest->>DB: UPDATE chat_conversations SET updated_at = NOW()
        Nest-)User: SSE event: done { status: "completed" }
    end
```

---

### 2.3. Luồng Xác Nhận Tạo Phiếu Kỹ Thuật (`POST /api/v1/tickets/confirm`)

```mermaid
sequenceDiagram
    autonumber
    actor User as Khách hàng (UI)
    participant Fe as Frontend React
    participant Nest as Backend (NestJS)
    participant DB as PostgreSQL (support_tickets)
    actor Admin as Admin Kỹ thuật

    Note over User, Fe: Nhận event suggested_action: "create_ticket"
    Fe->>Fe: Hiển thị Thẻ Xác Nhận Tạo Phiếu Hỗ Trợ (Card UI)<br/>Điền sẵn: Model, Mã lỗi, Tóm tắt sự cố, Các bước đã thử
    User->>Fe: Kiểm tra / chỉnh sửa nhẹ thông tin và bấm [Gửi phiếu hỗ trợ]
    
    Fe->>Nest: POST /api/v1/tickets/confirm<br/>{ conversation_id, product_model, error_code, subject, description, mcp_tool_logs }
    Nest->>Nest: Validate dữ liệu qua ConfirmTicketDto (JWT User Guard)
    Nest->>DB: INSERT INTO support_tickets (status: 'open', user_id, conversation_id, ...)
    DB-->>Nest: Ticket vừa tạo (id, ticketCode, status: 'open')
    Nest-->>Fe: HTTP 201 Created { id, ticketCode, status: 'open' }
    Fe-->>User: Thông báo tạo phiếu thành công + chuyển sang trang /tickets

    %% PHẢN HỒI VÀ XỬ LÝ TICKET
    Note over Admin, DB: XỬ LÝ VÀ PHẢN HỒI TICKET
    Admin->>Nest: GET /api/v1/tickets
    Nest->>DB: SELECT * FROM support_tickets ORDER BY created_at DESC
    DB-->>Nest: Danh sách tickets
    Nest-->>Admin: HTTP 200 OK (danh sách tickets toàn hệ thống)

    Admin->>Nest: PATCH /api/v1/tickets/:id/status { status: 'in_progress' }
    Nest->>DB: UPDATE support_tickets SET status = 'in_progress'
    
    Admin->>Nest: POST /api/v1/tickets/:id/messages { content: "Kỹ thuật viên sẽ liên hệ lúc 14h..." }
    Nest->>DB: INSERT INTO ticket_messages (ticket_id, sender: 'admin', content)
    
    User->>Nest: Polling GET /api/v1/tickets/:id/messages
    Nest->>DB: SELECT * FROM ticket_messages WHERE ticket_id = :id
    DB-->>Nest: Tin nhắn thread
    Nest-->>User: HTTP 200 OK (hiển thị tin nhắn từ Admin)
```

---

## 3. MA TRẬN TRUY VẾT YÊU CẦU (REQUIREMENTS TRACEABILITY MATRIX - RTM)

Bảng ma trận ánh xạ 100% từ Yêu cầu chức năng (`FR-*`) sang Endpoint trong `API_CONTRACT.md`, Bảng Cơ sở dữ liệu và Kịch bản kiểm thử Ground Truth:

| Mã Yêu Cầu (FR) | Tên Chức Năng | API Endpoint Ánh Xạ | Bảng DB Liên Quan | Kịch Bản Kiểm Thử Ground Truth (Test Case) |
| :--- | :--- | :--- | :--- | :--- |
| **FR-AUTH-REG** | Đăng ký tài khoản | `POST /api/v1/auth/register` | `users` | TC-AUTH-01: Đăng ký email mới thành công trả về `201` và JWT token. |
| **FR-AUTH-LOGIN** | Đăng nhập hệ thống | `POST /api/v1/auth/login` | `users` | TC-AUTH-02: Đăng nhập sai pass trả về `401 Unauthorized`. |
| **FR-PROD-CRUD** | Quản lý thiết bị | `GET/POST/PATCH/DELETE /api/v1/products` | `products` | TC-PROD-01: User thường tạo sản phẩm bị chặn `403 Forbidden`. |
| **FR-KB-UPLOAD** | Upload Chunk-First | `POST /api/v1/documents/upload` | `knowledge_documents`, `document_chunks` | TC-KB-01: Upload PDF 10 trang bóc tách chunks thô lưu DB, trả `202 Accepted` ngay. |
| **FR-KB-DELETE** | Xóa sạch Cascade & File Unlink | `DELETE /api/v1/documents/:id` | `knowledge_documents`, `document_chunks` | TC-KB-02: Xóa tài liệu thành công, truy vấn `document_chunks` bằng `document_id` trả về 0 bản ghi; file trong `./uploads/` bị xóa. |
| **FR-KB-VIEWER** | Xem file gốc (Backlog) | `GET /api/v1/documents/:id/download` | `knowledge_documents` | TC-KB-03: Trả về file stream PDF nhị phân với đúng header Content-Disposition. |
| **FR-CHAT-CONV** | Đa hội thoại & Lịch sử | `GET/POST/DELETE /api/v1/conversations`, `/messages` | `chat_conversations`, `chat_messages` | TC-CONV-01: User A không thể đọc danh sách messages của User B (`403 Forbidden`). |
| **FR-CHAT-STREAM** | Streaming SSE & Ngữ cảnh | `POST /api/v1/chat/stream` | `chat_conversations`, `chat_messages` | TC-CHAT-01: Truy vấn hỏi mã lỗi OE kế thừa câu trước, nhận đủ 5 sự kiện SSE, TTFT < 2s. |
| **FR-CHAT-RRF** | Hybrid Search RRF | `lookup_error_code` (MCP Tool) | `document_chunks` (fts + vector) | TC-RRF-01: Mã lỗi chính xác xếp hạng 1 nhờ cộng điểm RRF cả 2 nhánh FTS và Vector. |
| **FR-TICKET-CONFIRM** | Xác nhận tạo ticket từ UI | `POST /api/v1/tickets/confirm` | `support_tickets` | TC-TCK-01: Khách bấm xác nhận từ Card UI, tạo bản ghi `support_tickets` với `status: 'open'`. |
| **FR-TICKET-THREAD** | Thread trao đổi ticket | `GET/POST /api/v1/tickets/:id/messages` | `ticket_messages` | TC-TCK-02: Admin reply vào ticket, khách hàng polling thấy tin nhắn mới hiển thị tức thì. |
