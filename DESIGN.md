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

**B — Chat Đa Hội thoại Streaming SSE, Quản Lý Ngữ Cảnh & Lưu Trữ Bất Đồng Bộ:**

### 1. Phân định Trách nhiệm (Separation of Concerns)
- **PostgreSQL (Single Source of Truth):** Lưu trữ toàn bộ các bảng `chat_conversations` và `chat_messages`.
- **Backend (NestJS - Orchestrator):**
  - Quản lý phiên hội thoại (`ConversationsModule`), xác thực quyền sở hữu (`user_id = req.user.id`).
  - Lưu tin nhắn của người dùng trước khi gọi AI Service.
  - Truy vấn tối đa **9 tin nhắn lịch sử** (`history`) gần nhất trước đó (sắp xếp cũ $\rightarrow$ mới).
  - Proxy SSE từ AI Service xuống Frontend với zero-buffering (`X-Accel-Buffering: no`).
  - Phân tích ranh giới frame SSE (`\n\n`), tích lũy nội dung và metadata.
  - Lưu trữ tin nhắn `assistant` vào PostgreSQL sau khi nhận xong câu trả lời và cập nhật `conversations.updated_at`.
  - Chỉ phát sự kiện `done` xuống Frontend sau khi thao tác ghi DB thành công.
- **AI Service (FastAPI & LangGraph - Stateless Agent):**
  - Hoàn toàn **Stateless** đối với dữ liệu hội thoại: Không tự ý truy cập database của Backend để đọc messages. Mọi ngữ cảnh đều được truyền qua payload `history`.
  - Giới hạn Context: `history` (tối đa 9 tin nhắn) + `query` (câu hỏi hiện tại) = tối đa **10 messages** trong `GraphState`.
  - LangGraph Agent thực thi NLU, Query Rewriting (kế thừa model/mã lỗi từ lượt trước), kích hoạt 4 MCP Tools, thực hiện Hybrid Search RRF và stream 5 khung sự kiện SSE nghiệp vụ.

### 2. Vòng đời Phiên Hội thoại & Tin nhắn (Conversation & Message Lifecycle)
- **Tạo mới hội thoại:** Khách hàng có thể tạo chủ động (`POST /api/v1/conversations`) hoặc tự động tạo ngầm khi gửi câu hỏi đầu tiên tại `POST /api/v1/chat/stream` (`title = message.slice(0, 50)`). Khi tạo ngầm, NestJS phát sự kiện mở đầu `conversation_meta` xuống client.
- **Vòng đời tin nhắn (Message Lifecycle):**
  1. *User Message:* Được lưu vào bảng `chat_messages` (`sender = 'user'`) ngay khi Backend tiếp nhận request hợp lệ và xác minh quyền sở hữu conversation.
  2. *LLM Generation (Streaming):* Trong khi AI sinh câu trả lời, token được stream liên tục về Frontend; không lưu từng token vào database.
  3. *Assistant Message:* Khi AI Service báo hoàn tất (`event: done`), Backend thực hiện một thao tác DB bất đồng bộ duy nhất để insert một bản ghi `chat_messages` hoàn chỉnh (`sender = 'assistant'`) với metadata JSONB (`citations`, `safety_warning`, `suggested_action`).
  4. *Cập nhật thời gian:* Cập nhật `chat_conversations.updated_at = NOW()` để đưa hội thoại lên đầu danh sách.
  5. *Xác nhận hoàn tất:* Backend chỉ phát sự kiện `event: done` xuống Frontend sau khi bản ghi Assistant đã được lưu an toàn vào PostgreSQL.

### 3. Kiến trúc SSE Streaming & Phân tách Ranh giới Frame
- **Phân tách Frame SSE:** Một network chunk từ socket TCP không nhất thiết là một SSE event hoàn chỉnh. NestJS duy trì buffer và tách các frame theo ranh giới `\n\n`.
- **Zero-Buffering:** Đảm bảo header `X-Accel-Buffering: no` và `Cache-Control: no-cache, no-transform` trên toàn tuyến để đạt $TTFT < 2\text{s}$.
- **Xử lý Ngắt kết nối (Client Disconnect):** Khi người dùng đóng tab hoặc bấm hủy (`req.on('close')`), NestJS kích hoạt `AbortController` hủy ngay kết nối upstream tới FastAPI, giúp FastAPI hủy vòng lặp và dừng gọi LLM provider, tiết kiệm quota API.
- **Quy tắc Giao dịch DB:** Tuyệt đối không giữ mở database transaction trong toàn bộ thời gian chờ LLM stream.

### 4. Sơ đồ Tuần tự Chi tiết (End-to-End Chat Flow Sequence Diagram)

```mermaid
sequenceDiagram
    autonumber
    actor Client as Frontend (User)
    participant Nest as NestJS Backend (ChatModule/Conversations)
    participant DB as PostgreSQL (chat_conversations / chat_messages)
    participant FastAPI as FastAPI AI Service
    participant Agent as LangGraph Agent (ReAct + MCP)

    %% 1. Gửi request chat
    Client->>+Nest: POST /api/v1/chat/stream { conversation_id, message } (Bearer JWT)
    Note over Nest: Xác thực JWT & phân quyền user

    %% 2. Quản lý conversation
    alt conversation_id là null / rỗng
        Nest->>DB: INSERT INTO chat_conversations (user_id, title) VALUES (uid, message[:50])
        DB-->>Nest: Trả về new conversation_id
        Nest-->>Client: SSE event: conversation_meta { conversation_id, title }
    else conversation_id có sẵn
        Nest->>DB: SELECT * FROM chat_conversations WHERE id = :id AND user_id = :uid
        DB-->>Nest: Trả về conversation (hoặc 404/403 nếu sai quyền)
    end

    %% 3. Lưu User Message & Query History
    critical Lưu User Message trước khi gọi AI
        Nest->>DB: INSERT INTO chat_messages (conversation_id, sender='user', content=message)
        DB-->>Nest: Lưu thành công (current_user_message_id)
    end

    Nest->>DB: SELECT id, sender, content FROM chat_messages WHERE conversation_id = :id AND id != :current_id ORDER BY created_at DESC LIMIT 9
    DB-->>Nest: 9 tin nhắn gần nhất
    Note over Nest: Đảo ngược thành thứ tự cũ -> mới (max 9 items)

    %% 4. Gọi sang AI Service
    Nest->>+FastAPI: POST /api/v1/chat/stream { conversation_id, history: [<=9 msgs], query: message }
    Note over FastAPI,Agent: Pydantic validate (max_length=9)<br/>Chuyển history -> LangChain messages<br/>Nối query thành HumanMessage thứ 10

    FastAPI->>+Agent: Chạy ReAct Graph (NLU / Query Rewriting / MCP Tools)
    Agent-->>FastAPI: Trích xuất citations từ RRF Search chunks
    FastAPI-->>Nest: SSE event: citation { citations: [...] }
    Nest-->>Client: Proxy SSE event: citation

    opt Phát hiện thao tác tháo lắp nguy hiểm
        Agent-->>FastAPI: Cảnh báo an toàn từ prompt
        FastAPI-->>Nest: SSE event: safety_warning { safety_warning: "..." }
        Nest-->>Client: Proxy SSE event: safety_warning
    end

    loop Sinh token liên tục (Zero-buffering)
        Agent-->>FastAPI: LLM stream token
        FastAPI-->>Nest: SSE event: token { content: "..." }
        Nest-->>Client: Proxy SSE event: token (TTFT < 2s)
        Note over Nest: Tích lũy token vào accumulatedContent
    end

    opt Ngoài phạm vi / Không sửa được tại nhà
        Agent-->>FastAPI: Gợi ý hành động
        FastAPI-->>Nest: SSE event: suggested_action { action: "create_ticket", payload: {...} }
        Nest-->>Client: Proxy SSE event: suggested_action
    end

    Agent-->>-FastAPI: Agent hoàn tất sinh câu trả lời
    FastAPI-->>-Nest: SSE event: done { status: "completed" }

    %% 5. Bất đồng bộ lưu Assistant Message và phát done
    critical Lưu Assistant Message và cập nhật conversation
        Nest->>DB: INSERT INTO chat_messages (conversation_id, sender='assistant', content=accumulatedContent, citations, safety_warning, suggested_action)
        DB-->>Nest: Lưu bản ghi thành công
        Nest->>DB: UPDATE chat_conversations SET updated_at = NOW() WHERE id = :id
        DB-->>Nest: Cập nhật thành công
    end

    Nest-->>-Client: SSE event: done { status: "completed" }
    Note over Client: Hoàn tất lượt chat. Render đầy đủ tin nhắn, Citation badges và Ticket Card nếu có.
```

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
