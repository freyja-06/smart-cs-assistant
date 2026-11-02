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

## Luồng nghiệp vụ cốt lõi

**A — Ingestion (Admin nạp tài liệu):** Admin upload PDF/DOCX theo Product → Backend lưu file, tạo `knowledge_documents` (status `pending`), trả 202 ngay → background task chunking theo cấu trúc tiêu đề + gắn metadata → gọi AI Service `/api/v1/ingest` để embedding và lưu `document_chunks` → Frontend polling tiến độ.

**B — Chat & Diagnosis (Khách hàng chẩn đoán lỗi):** User chat qua SSE → LangGraph Agent tự nhận diện `product_model`, gọi MCP tools (`search_user_manuals`, `lookup_error_code` hybrid, `check_warranty_policy`) → trả lời kèm citation + safety warning. Không tìm thấy thông tin → từ chối rõ ràng + gợi ý tạo Ticket. Khách xác nhận → Agent trả `suggested_action: create_ticket`, Frontend hiện nút xác nhận, Backend tạo Ticket khi khách bấm (không tự động).

**C — Ticket Handling (Admin xử lý Support Ticket):** Admin xem danh sách Ticket (kèm log MCP tool call), đổi status thủ công (`open → in_progress → closed`), trả lời trong thread riêng (`ticket_messages`). Customer xem reply qua polling `GET /tickets/:id/messages`.

## Hạn chế đã biết

- Safety Warning phụ thuộc hoàn toàn vào prompt, không có node hậu kiểm bắt buộc.
- Nhận diện Product Model qua NLU có thể sai với tên model gần giống.
- Async ingestion không có retry tự động.
- Dimension embedding cố định `vector(768)` — đổi provider giữa kỳ cần re-embed toàn bộ dữ liệu.

Chi tiết đầy đủ: xem Mục 7 của spec business-logic.
