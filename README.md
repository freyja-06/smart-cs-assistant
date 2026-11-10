# Smart Customer Support & Knowledge Base

Hệ thống CSKH thông minh dùng RAG (Retrieval-Augmented Generation) + MCP (Model Context Protocol) để trả lời chính xác các câu hỏi về **hướng dẫn sử dụng thiết bị, mã lỗi kỹ thuật và chính sách bảo hành**, dựa trên đúng tài liệu kỹ thuật gốc (có trích dẫn trang) thay vì chatbot kịch bản cứng.

> Bài tập lớn môn Trí tuệ nhân tạo — Track 1.1 (Application Track). Xem chi tiết phân công & kiến trúc tại [`phân công.md`](./phân%20công.md) và các spec trong [`docs/superpowers/specs/`](./docs/superpowers/specs/).

## 🏗️ Kiến trúc tổng thể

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

- **Frontend**: Customer Chat Portal (streaming SSE, citation tags, safety warnings) + Admin Knowledge Base Dashboard (upload Manual/Policy, quản lý Ticket).
- **Backend (NestJS)**: Orchestrator nghiệp vụ — Auth (JWT, role `admin`/`user`), quản lý Product/Document/Ticket, xử lý ingestion bất đồng bộ (async đơn giản, không Redis/BullMQ), forward SSE từ AI Service.
- **AI Service (FastAPI)**: LangGraph Agent (1 node ReAct/Tool-calling) + MCP Server với 4 tools nghiệp vụ CSKH; LLM & Embedding dùng **Factory Pattern**, chuyển đổi linh hoạt giữa `shopaikey` (OpenAI-compatible) và Ollama local.
- **Database**: PostgreSQL + pgvector (1 container duy nhất, gộp Relational DB và Vector DB).

## 💡 Business Logic cốt lõi

1. **Admin nạp tài liệu**: Upload PDF/DOCX (User Manual / Chính sách bảo hành) theo từng Product → chunking theo cấu trúc tiêu đề (Thông số kỹ thuật, Hướng dẫn lắp đặt, Bảng mã lỗi, Cảnh báo an toàn, Điều khoản bảo hành) → embedding → lưu `document_chunks` (pgvector) với metadata (`product_model`, `doc_type`, `page_number`...).
2. **Khách hàng chat & chẩn đoán lỗi**: AI tự nhận diện model máy qua NLU, gọi MCP tools (`search_user_manuals`, `lookup_error_code` — hybrid search, `check_warranty_policy`) để trả lời có trích dẫn nguồn + cảnh báo an toàn. Nếu câu hỏi ngoài phạm vi tài liệu, AI từ chối trả lời rõ ràng và gợi ý tạo Ticket.
3. **Tạo phiếu hỗ trợ kỹ thuật**: Khi khách xác nhận đã thử các bước mà vẫn lỗi, Agent đề xuất hành động (`suggested_action: create_ticket`); khách phải **bấm xác nhận trên UI** mới thực sự tạo `support_ticket` (MCP tool `create_support_ticket` không tự động gọi).
4. **Admin xử lý Ticket**: Xem danh sách Ticket (kèm log MCP tool call dẫn tới ticket), đổi trạng thái thủ công (`open → in_progress → closed`), trả lời khách qua **thread riêng trên từng Ticket** (không gộp vào chat AI gốc); khách nhận phản hồi qua polling.

Chi tiết đầy đủ: data model (ERD), MCP tool schema, API contract, luồng nghiệp vụ → xem [`docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md`](./docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md).

## 📁 Cấu trúc dự án (Monorepo)

```
smart-cs-assistant/
├── frontend/               # React + Vite + TypeScript + Tailwind CSS
│   ├── src/
│   │   ├── pages/          # Customer Chat Portal, Admin Dashboard
│   │   ├── services/       # API clients
│   │   └── types/          # TypeScript types
│   └── Dockerfile
├── backend/                 # NestJS (TypeScript + TypeORM)
│   ├── src/
│   │   ├── database/        # Entities & migrations
│   │   ├── modules/         # auth, products, documents, tickets, chat
│   │   └── main.ts
│   └── Dockerfile
├── ai-service/               # FastAPI + LangGraph + MCP (Python 3.11+)
│   ├── app/
│   │   ├── api/              # REST endpoints (chat/stream, ingest, health)
│   │   ├── services/         # agents (LangGraph), llm/ & embedding/ (Factory Pattern)
│   │   ├── mcp/               # MCP Server: search_user_manuals, lookup_error_code,
│   │   │                      # check_warranty_policy, create_support_ticket
│   │   └── main.py
│   └── Dockerfile
├── docs/                      # Báo cáo SP1/SP2/SP3, Dataset Manuals, specs kiến trúc
├── scripts/                   # Setup script, AI MR Review cho GitLab CI
├── docker-compose.yml         # Khởi chạy toàn bộ hệ thống (4 container)
└── .gitlab-ci.yml             # Lint, Test, AI Merge Request Reviewer
```

## 🚀 Bắt đầu nhanh

### Yêu cầu
- Docker Desktop & Docker Compose
- Node.js 20+ (nếu chạy local không qua Docker)
- Python 3.11+ (nếu chạy local không qua Docker)

### Cách 1: Docker (khuyến nghị)

1. **Tạo file môi trường** (file `.env` không được commit vào git, phải tự tạo khi clone mới):
   ```bash
   cp .env.example .env
   ```

2. **Điền API key vào `.env`** — ít nhất 1 trong 2 provider tuỳ `LLM_PROVIDER`/`EMBEDDING_PROVIDER` bạn chọn:
   ```env
   LLM_PROVIDER=shopaikey          # hoặc 'ollama'
   EMBEDDING_PROVIDER=shopaikey    # hoặc 'ollama'
   SHOPAIKEY_API_KEY=your-key-here
   JWT_SECRET=change-me-in-production
   ```

3. **Khởi chạy toàn bộ hệ thống**:
   ```bash
   docker-compose up --build
   ```

4. **Truy cập ứng dụng**:
   - Frontend: http://localhost:5173
   - Backend Swagger: http://localhost:3000/api/docs
   - AI Service Docs: http://localhost:8000/docs

### Cách 2: Chạy local (không dùng Docker)

**Backend:**
```bash
cd backend
npm install
npm run start:dev
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev
```

**AI Service:**
```bash
cd ai-service
python -m venv .venv
.venv\Scripts\activate      # Windows; Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

**Database:**
```bash
docker run -d \
  --name smart-cs-postgres \
  -e POSTGRES_PASSWORD=postgres \
  -e POSTGRES_DB=smart_cs_db \
  -p 5432:5432 \
  pgvector/pgvector:pg16
```

## 📚 API Endpoints chính

Toàn bộ chi tiết hợp đồng API, cấu trúc Request/Response, mã HTTP, validation constraints và 5 khung sự kiện SSE chuẩn xem tại: **[`API_CONTRACT.md`](./API_CONTRACT.md)**.

### Backend (Port 3000)

| Method | Endpoint | Mô tả |
|--------|----------|-------------|
| POST | `/api/v1/auth/login`, `/register` | Đăng nhập/đăng ký tài khoản (JWT) |
| GET | `/api/v1/auth/me` | Lấy thông tin user hiện tại từ token |
| GET/POST/PATCH/DELETE | `/api/v1/products` | CRUD danh mục thiết bị điện máy (Admin thêm/sửa/xóa) |
| POST | `/api/v1/documents/upload` | Admin upload tài liệu PDF/DOCX (Chunk-first & lưu DB thô) |
| GET | `/api/v1/documents` | Admin xem danh sách tài liệu tri thức |
| GET | `/api/v1/documents/:id/status` | Polling tiến độ xử lý tài liệu (0-100%) |
| GET | `/api/v1/documents/:id/progress-stream` | Luồng SSE theo dõi tiến độ embedding thời gian thực |
| DELETE | `/api/v1/documents/:id` | **MỚI**: Xóa sạch cascade `document_chunks` và xóa file vật lý an toàn |
| GET | `/api/v1/conversations` | Danh sách các phiên hội thoại của người dùng |
| POST | `/api/v1/conversations` | Khởi tạo phiên hội thoại mới |
| GET | `/api/v1/conversations/:id/messages` | Xem lịch sử tin nhắn của phiên (kèm Citations & Safety Warnings) |
| PATCH/DELETE | `/api/v1/conversations/:id` | Đổi tên hoặc xóa cuộc trò chuyện |
| POST | `/api/v1/chat/stream` | Chat đa hội thoại streaming SSE proxy zero-buffering (TTFT < 2s) |
| POST | `/api/v1/tickets/confirm` | **MỚI**: Khách xác nhận tạo Ticket từ Card UI dưới tin nhắn AI |
| GET | `/api/v1/tickets` | Quản lý Ticket (Admin xem tất cả, User xem của mình) |
| GET/PATCH | `/api/v1/tickets/:id` | Xem chi tiết Ticket và Admin cập nhật trạng thái |
| POST | `/api/v1/tickets/:id/messages` | Thread phản hồi riêng trên Ticket giữa Admin và Khách |

### AI Service (Port 8000)

| Method | Endpoint | Mô tả |
|--------|----------|-------------|
| GET | `/health` | Health check & kiểm tra kết nối pgvector |
| POST | `/api/v1/ingest/trigger` | Kích hoạt batch embedding vector $\mathbb{R}^{768}$ (chống duplicate) |
| GET | `/api/v1/ingest/stream/{document_id}` | Phát SSE tiến độ batch embedding nội bộ cho Backend |
| POST | `/api/v1/chat/stream` | LangGraph ReAct Agent kế thừa 8-10 tin nhắn lịch sử và kích hoạt 4 MCP Tools |

## 🧪 Kiểm tra nhanh sau khi chạy

```bash
curl http://localhost:3000/api/v1/health
curl http://localhost:8000/health
```

## 📖 Tài liệu liên quan

- [`phân công.md`](./phân%20công.md) — Phân công công việc & kiến trúc tổng thể cho 5 thành viên
- [`docs/superpowers/specs/2026-10-24-progressive-integration-architecture.md`](./docs/superpowers/specs/2026-10-24-progressive-integration-architecture.md) — Kiến trúc tích hợp theo từng Phase, Database Schema, Docker Compose
- [`docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md`](./docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md) — Business logic chi tiết, MCP Tools schema, ERD, API Contracts
- [`docs/QUICKSTART.md`](./docs/QUICKSTART.md) — Hướng dẫn chi tiết cho từng vai trò

## 🗓️ Lộ trình phát triển

### Giai đoạn 1: Khởi động & Phân tích ✅
- [x] Khởi tạo GitLab repo, Docker Compose, cấu trúc `ai-service`
- [x] Khởi tạo NestJS, DB Schema cơ bản (Products)
- [x] Khởi tạo React + Tailwind, dựng khung UI tĩnh

### Giai đoạn 2: Phát triển lõi RAG/MCP & Ingestion (đang thực hiện)
- [ ] Auth module (JWT, role `admin`/`user`) — TV2
- [ ] Document Upload API + async ingestion pipeline (không Redis/BullMQ) — TV2
- [ ] Chunking theo cấu trúc Manual + Embedding Factory Pattern (shopaikey/Ollama) — TV1
- [ ] 4 MCP Tools: `search_user_manuals`, `lookup_error_code` (hybrid search), `check_warranty_policy`, `create_support_ticket` — TV1
- [ ] Admin Dashboard: Upload tài liệu, Progress Bar — TV3

### Giai đoạn 3: Streaming Chatbot & Ticket Workflow
- [ ] LangGraph Agent (1 node ReAct/Tool-calling) + SSE streaming end-to-end — TV1 & TV2
- [ ] Luồng xác nhận tạo Ticket (`suggested_action` → `/tickets/confirm`) — TV2 & TV3
- [ ] Thread phản hồi riêng trên Ticket (Admin ↔ Customer, polling) — TV2 & TV3
- [ ] Đo lường Precision@k, Recall@k, Faithfulness trên bộ Ground Truth — TV5

### Giai đoạn 4: Đóng gói, Demo & Nghiệm thu
- [ ] Fix bug, tối ưu giao diện, kiểm tra `docker-compose up` chạy mượt trên máy sạch
- [ ] Hoàn thiện Sản phẩm 2 (Báo cáo sản phẩm) & Sản phẩm 3 (AI Usage Log)
- [ ] Quay Video Demo

## 👥 Thành viên nhóm

| Mã TV | Vai trò |
| :--- | :--- |
| TV1 | Team Lead, AI/RAG Engineer & DevOps |
| TV2 | Backend Developer (NestJS & Database) |
| TV3 | Frontend Developer (React & Tailwind) |
| TV4 | Business Analyst, Product & Doc Lead |
| TV5 | QA Engineer, AI Evaluator & AI Usage Log Lead |

Chi tiết trọng trách từng thành viên: xem [`phân công.md`](./phân%20công.md).

## 🆘 Troubleshooting

### Port đã được sử dụng
```bash
netstat -ano | findstr :3000
# Kill process hoặc đổi port trong docker-compose.yml
```

### Lỗi kết nối Database
```bash
docker ps | grep postgres
docker logs smart-cs-postgres
```

### Frontend không kết nối được Backend
- Kiểm tra CORS trong `backend/src/main.ts`
- Kiểm tra `VITE_API_URL` trong `frontend/.env`
- Kiểm tra network trong `docker-compose.yml`

### AI Service không khởi động được / healthcheck fail liên tục
- Kiểm tra `ai-service/app/main.py` cần chạy qua `uvicorn app.main:app --host 0.0.0.0 --port 8000` (không dùng `python -m app.main`)
- Kiểm tra đã điền đúng `SHOPAIKEY_API_KEY`/Ollama config trong `.env` theo `LLM_PROVIDER`/`EMBEDDING_PROVIDER` đã chọn

---

**Trạng thái**: Giai đoạn 2 — Phát triển lõi RAG/MCP & Ingestion
