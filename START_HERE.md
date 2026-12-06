# 🎉 Phase 1 Complete - Getting Started Guide

**Status**: ✅ Ready to Run  
**Date**: 2026-10-24  
**Commit**: `666f3a5` - Phase 1 Implementation (Synchronized API Contracts)

---

## What You Have Now

A **fully working skeleton** of your Smart CS Assistant with:

✅ **NestJS Backend** - Auth (`JWT` + `RBAC`) & Products API with full CRUD operations (`GET`, `POST`, `PATCH`, `DELETE /api/v1/products`)  
✅ **React Frontend** - Customer & Admin portals with Tailwind CSS, Zustand Auth Store, and React Query  
✅ **FastAPI AI Service** - Health check ready for Phase 2 (`/api/v1/ingest`, `/api/v1/chat/stream`)  
✅ **PostgreSQL + pgvector** - Database ready for RAG (8-table ERD with `ENUM` types)  
✅ **Docker Compose** - All services orchestrated  
✅ **Complete Documentation** - Ready for your team

---

## 🚀 Quick Start (5 Minutes)

### 1. Setup Environment

**Windows:**
```bash
.\scripts\setup-dev.bat
```

**Linux/Mac:**
```bash
chmod +x scripts/setup-dev.sh
./scripts/setup-dev.sh
```

### 2. Configure `.env` and `frontend/.env`

Edit root `.env` (and `backend/.env`):
```env
OTHER_API_KEY=your-actual-api-key-here
OTHER_BASE_URL=https://api.shopaikey.com/v1
OTHER_MODEL=gpt-4o-mini

SEED_ADMIN_EMAIL=admin@smartcs.com
SEED_ADMIN_PASSWORD=<choose-a-strong-password>   # required, no default — set your own
SEED_USER_PASSWORD=<choose-a-strong-password>    # optional, set your own or omit for default
```
*(Hoặc dùng Ollama local không cần API key: set `LLM_PROVIDER=ollama`)*

Ensure `frontend/.env` disables mock auth so Frontend calls the real NestJS Backend:
```env
VITE_API_URL=http://localhost:3000/api/v1
VITE_MOCK_AUTH=false
```

Hoặc dùng Ollama local (không cần API key): set `LLM_PROVIDER=ollama`.

### 3. Start Everything

```bash
docker-compose up --build

# use when you change .env and wanna disable docker cache env
docker compose up -d --force-recreate 
```

Wait ~2 minutes for all services to start.

### 4. Test It Works

**Open these URLs:**

- 🌐 Frontend: http://localhost:5173
- 📚 Backend API Docs: http://localhost:3000/api/docs
- 🤖 AI Service Docs: http://localhost:8000/docs

**Seed initial database (2 accounts + 10 products):**
Requires PostgreSQL running with `DATABASE_URL` configured. Note that products routes now require authentication.
Both `SEED_ADMIN_PASSWORD` and `SEED_USER_PASSWORD` must be set in `backend/.env` first (required, no defaults). Admin email is configurable via `SEED_ADMIN_EMAIL` (defaults to `admin@smartcs.com`).

Accounts created:
- Admin: `admin@smartcs.com` (or configured `SEED_ADMIN_EMAIL`, password from `SEED_ADMIN_PASSWORD`)
- User: `user1@smartcs.com` (password from `SEED_USER_PASSWORD`, or a generated default if unset — check seed script output)

```bash
# Windows
.\scripts\seed-products.bat

# Linux/Mac
chmod +x scripts/seed-products.sh
./scripts/seed-products.sh
```

Log in and refresh http://localhost:5173 to view and manage products!

---

## 📁 Project Structure

```
smart-cs-assistant/
├── frontend/           # React + Vite + Tailwind
│   ├── src/
│   │   ├── pages/     # ProductList.tsx, CustomerChat.tsx, admin/AdminProducts.tsx
│   │   ├── services/  # API layer (auth.ts, products.ts, api.ts)
│   │   ├── store/     # authStore.ts (Zustand)
│   │   └── types/     # TypeScript types (auth.ts, product.ts)
│   └── Dockerfile
│
├── backend/           # NestJS + TypeORM
│   ├── src/
│   │   ├── database/
│   │   │   └── entities/
│   │   │       ├── product.entity.ts (✅ Complete with ENUM category)
│   │   │       └── user.entity.ts (✅ Complete with ENUM role)
│   │   └── modules/
│   │       ├── auth/      (✅ Login & Register with snake_case contract)
│   │       └── products/  (✅ Full CRUD with Admin RBAC guard)
│   └── Dockerfile
│
├── ai-service/        # FastAPI + LangGraph
│   ├── src/
│   │   ├── agents/    (Ready for Phase 2)
│   │   └── mcp_server/
│   └── Dockerfile
│
├── docs/
│   ├── superpowers/specs/
│   │   ├── 2026-10-24-progressive-integration-architecture.md
│   │   └── 2026-10-26-business-logic-tech-stack-design.md
│   ├── QUICKSTART.md       # Detailed guide for team
│   ├── PHASE1_CHECKLIST.md # Verification checklist
│   └── PHASE1_SUMMARY.md   # Implementation summary
│
├── scripts/
│   ├── setup-dev.bat/.sh      # Environment setup
│   └── seed-products.bat/.sh  # Sample data
│
├── docker-compose.yml  # All 4 services
├── .env.example       # Template
└── README.md          # Project overview
```

---

## 🎯 What Each Team Member Can Do Now

### TV1 (AI Specialist)

**Your workspace**: `ai-service/`

**You can start Phase 2 immediately:**

1. **Document Ingestion & Embedding** (Week 2)
   - Implement `POST /api/v1/ingest` (Internal REST API called by Backend)
   - Accept document chunks + metadata, generate vector embeddings (768 dims), and store in `document_chunks`

2. **Vector Storage & Hybrid Search** (Week 2)
   - Query `document_chunks` using pgvector + keyword matching
   - Expose 4 MCP tools: `search_user_manuals`, `lookup_error_code`, `check_warranty_policy`, `create_support_ticket`

3. **RAG Pipeline & Streaming Chat** (Week 2-3)
   - Build LangGraph single ReAct Agent node
   - Expose `POST /api/v1/chat/stream` (SSE)

### TV2 (Backend Developer)

**Their workspace**: `backend/`

**They can start:**

1. **Authentication & Products Verification** (Week 2)
   - Ensure `POST /api/v1/auth/login` returns `{ access_token, token_type: 'bearer', user: { id, email, full_name, role } }`
   - Ensure `POST /api/v1/auth/register` accepts `{ full_name, email, password }` and returns `201` (or `409` on duplicate email)
   - Ensure `POST`, `PATCH`, `DELETE /api/v1/products/:id` enforce `@Roles('admin')` (`403 Forbidden` for `user`)

2. **Documents Module** (Week 2-3)
   - Upload PDF/DOCX files (`POST /api/v1/documents/upload`)
   - Store metadata in PostgreSQL and call `POST /api/v1/ingest` on AI Service
   - Expose `GET /api/v1/documents/:id/status` and `GET /api/v1/documents`

3. **Tickets & Chat Proxy Module** (Week 2-3)
   - SSE proxy `POST /api/v1/chat/stream` and history `GET /api/v1/conversations/:id/messages`
   - Ticket confirmation `POST /api/v1/tickets/confirm` (for `user` role)
   - Ticket management `GET /api/v1/tickets`, `PATCH /api/v1/tickets/:id/status`, and thread `GET/POST /api/v1/tickets/:id/messages`

### TV3 (Frontend Developer)

**Their workspace**: `frontend/`

**They can start:**

1. **Authentication & Role Layouts** (Week 2)
   - `user`: `/products`, `/chat`, `/tickets` (`CustomerLayout`)
   - `admin`: `/admin/products`, `/admin/documents`, `/admin/tickets`, `/admin/chat` (`AdminLayout`)

2. **Admin Dashboard** (Week 2-3)
   - Full Product CRUD in `AdminProducts.tsx` (`GET`, `POST`, `PATCH`, `DELETE /api/v1/products`)
   - Document upload interface + indexing progress polling
   - RAG testing chat at `/admin/chat`

3. **Customer Portal & Ticket Confirmation** (Week 3)
   - Streaming chat interface with citations and safety warnings
   - Confirm ticket creation button (`POST /api/v1/tickets/confirm`) when AI emits `suggested_action: "create_ticket"`

---

## 🧪 Testing & Verification

### Health Checks

```bash
# Backend
curl http://localhost:3000/api/v1/health

# AI Service
curl http://localhost:8000/health
```

### API Testing

**Login as Admin to get Bearer Token:**
```bash
curl -X POST http://localhost:3000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "admin@smartcs.com",
    "password": "Admin@123456"
  }'
```

**Create a product (Admin only):**
```bash
curl -X POST http://localhost:3000/api/v1/products \
  -H "Authorization: Bearer <ACCESS_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "modelCode": "TEST-123",
    "name": "Test Product",
    "category": "tv",
    "description": "Test description",
    "manufacturer": "Test Manufacturer"
  }'
```

**Update a product (Admin only):**
```bash
curl -X PATCH http://localhost:3000/api/v1/products/<PRODUCT_ID> \
  -H "Authorization: Bearer <ACCESS_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Updated Product Name"
  }'
```

**Delete a product (Admin only):**
```bash
curl -X DELETE http://localhost:3000/api/v1/products/<PRODUCT_ID> \
  -H "Authorization: Bearer <ACCESS_TOKEN>"
```

**List all products (Authenticated User or Admin):**
```bash
curl http://localhost:3000/api/v1/products \
  -H "Authorization: Bearer <ACCESS_TOKEN>"
```

---

## 6. API Contracts giữa các Service (Chuẩn hóa `/api/v1`)

> **Single Source of Truth:** Toàn bộ đặc tả chi tiết, schema validation, HTTP codes và ví dụ payload của 100% API (Backend, AI Service, 4 MCP Tools) được quy định thống nhất tại:  
> 👉 **[`API_CONTRACT.md`](./API_CONTRACT.md)** (hoặc bản sao tại [`docs/API_CONTRACT.md`](./docs/API_CONTRACT.md)).

### 6.1. Backend ↔ AI Service (Internal REST & SSE)
```
GET  /health                                         (AI Service health check & pgvector status)
POST /api/v1/ingest/trigger                          (Backend trigger batch embedding R^768, async 202 Accepted)
GET  /api/v1/ingest/stream/{document_id}             (Internal SSE: started, progress, completed, error)
POST /api/v1/chat/stream                             (Internal LangGraph ReAct: message, product_model, history [8-10 msgs])
     response (SSE events):
       event: token            data: { content: string }
       event: citation         data: { citations: [...] }
       event: safety_warning   data: { safety_warning: string }
       event: suggested_action data: { action: "create_ticket", payload: {...} }
       event: done             data: { status: "completed" }
       event: error            data: { message: string }
```

### 6.2. Frontend ↔ Backend (`http://localhost:3000/api/v1`)

```
-- Auth & Users --
POST   /api/v1/auth/register                         (Public: full_name, email, password -> 201 Created)
POST   /api/v1/auth/login                            (Public: email, password -> access_token, user)
GET    /api/v1/auth/me                               (JwtAuthGuard: user & admin profile)

-- Products --
GET    /api/v1/products                              (JwtAuthGuard: user & admin danh sách thiết bị)
GET    /api/v1/products/:id                          (JwtAuthGuard: user & admin chi tiết thiết bị)
POST   /api/v1/products                              (@Roles('admin'): thêm thiết bị)
PATCH  /api/v1/products/:id                          (@Roles('admin'): sửa thiết bị)
DELETE /api/v1/products/:id                          (@Roles('admin'): xóa thiết bị)

-- Documents (Ingestion & Cascade Clean) --
POST   /api/v1/documents/upload                      (@Roles('admin'), multipart: bóc tách chunk-first, lưu DB thô -> 202 Accepted)
GET    /api/v1/documents                             (@Roles('admin'): danh sách tài liệu tri thức)
GET    /api/v1/documents/:id/status                  (@Roles('admin'): polling tiến độ embedding)
GET    /api/v1/documents/:id/progress-stream         (@Roles('admin'): luồng SSE tiến độ embedding real-time)
DELETE /api/v1/documents/:id                         (@Roles('admin'): MỚI - cascade xóa sạch document_chunks + fs.unlink file)
GET    /api/v1/documents/:id/download                (JwtAuthGuard: BACKLOG - viewer file PDF gốc theo trang trích dẫn)

-- Conversations (Multi-turn Context) --
GET    /api/v1/conversations                         (JwtAuthGuard: danh sách phiên của user ORDER BY updated_at DESC)
POST   /api/v1/conversations                         (JwtAuthGuard: khởi tạo phiên hội thoại mới)
GET    /api/v1/conversations/:id/messages            (JwtAuthGuard: lịch sử tin nhắn kèm metadata citations, safety, action)
PATCH  /api/v1/conversations/:id                     (JwtAuthGuard: đổi tên tiêu đề hội thoại)
DELETE /api/v1/conversations/:id                     (JwtAuthGuard: xóa phiên hội thoại cascade)

-- Chat (Zero-Buffering SSE Stream) --
POST   /api/v1/chat/stream                           (JwtAuthGuard: SSE Stream proxy zero-buffering X-Accel-Buffering: no)
       * Tự tạo conversation nếu rỗng và phát event: conversation_meta
       * Truy vấn 8-10 tin nhắn gần nhất chuyển sang AI Service
       * Pipe 5 sự kiện SSE: token, citation, safety_warning, suggested_action, done

-- Tickets & Support --
POST   /api/v1/tickets/confirm                       (user only: khách bấm xác nhận từ Card UI -> status = 'open')
GET    /api/v1/tickets                               (user: xem phiếu của mình, admin: xem toàn hệ thống)
GET    /api/v1/tickets/:id                           (user & admin: chi tiết ticket & thread reply)
PATCH  /api/v1/tickets/:id/status                    (@Roles('admin'): chuyển open -> in_progress -> closed)
POST   /api/v1/tickets/:id/messages                  (user & admin: trao đổi tin nhắn trong thread riêng của Ticket)
```

---

**Questions?** Check `docs/QUICKSTART.md` or the architecture specs at `docs/superpowers/specs/`.