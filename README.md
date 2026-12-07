# Smart CS Assistant — Hệ thống CSKH & Tra cứu Tri thức Kỹ thuật Điện máy

[![CI](https://github.com/freyja-06/smart-cs-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/freyja-06/smart-cs-assistant/actions/workflows/ci.yml)
[![Docker Build](https://github.com/freyja-06/smart-cs-assistant/actions/workflows/docker-build.yml/badge.svg)](https://github.com/freyja-06/smart-cs-assistant/actions/workflows/docker-build.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](./ai-service)
[![FastAPI](https://img.shields.io/badge/FastAPI-AI%20Service-009688?logo=fastapi&logoColor=white)](./ai-service)
[![NestJS](https://img.shields.io/badge/NestJS-Backend-E0234E?logo=nestjs&logoColor=white)](./backend)
[![React 19](https://img.shields.io/badge/React-19%20%2B%20Vite-61DAFB?logo=react&logoColor=black)](./frontend)
[![PostgreSQL 16 + pgvector](https://img.shields.io/badge/PostgreSQL%2016-pgvector%20%2B%20FTS-4169E1?logo=postgresql&logoColor=white)](./docs/database/ERD.md)
[![Docker Compose](https://img.shields.io/badge/Docker-5%20Containers-2496ED?logo=docker&logoColor=white)](./docker-compose.yml)

**Smart CS Assistant** là nền tảng Chăm sóc Khách hàng và Tra cứu Tri thức Kỹ thuật chuyên sâu cho ngành **thiết bị điện máy tiêu dùng** (máy giặt, điều hòa, nồi chiên không dầu, thiết bị mạng). Hệ thống kết hợp **Deterministic RAG Pipeline 7 Tầng**, **Hybrid Search RRF (`pgvector` + PostgreSQL Full-Text Search)**, **LangGraph Single-Shot** và **Internal MCP Execution bảo mật 2 lớp**, giúp trả lời chính xác hướng dẫn sử dụng, mã lỗi kỹ thuật và chính sách bảo hành có **trích dẫn từng trang tài liệu gốc**, **cảnh báo an toàn tự động** và **quy trình tạo phiếu hỗ trợ Human-in-the-Loop (HITL)**.

> **Trạng thái:** Hoàn thiện toàn bộ sản phẩm (`develop` → sẵn sàng merge `main`). Xem hợp đồng API tại [`API_CONTRACT.md`](./API_CONTRACT.md) và kết quả nghiệm thu Gate G4 tại [`docs/benchmarks/phase4_pipeline_report.md`](./docs/benchmarks/phase4_pipeline_report.md).

---

## ✨ Điểm nổi bật & Cam kết Chất lượng

| Trụ cột | Cơ chế kỹ thuật | Kết quả kiểm chứng thực tế |
| :--- | :--- | :--- |
| **Chính xác (Grounded RAG)** | Hybrid Search RRF (`vec=1.0`, `fts=0.8`, `k=60`, boost `1.5` cho exact keyword) + `CatalogMemoryIndex` trong RAM + `ChunkingService` bảo toàn bảng mã lỗi PDF liên trang. | **Recall@5: `90.91%`**, **MRR@5: `84.85%`**, **Error-Code Accuracy: `100%`**, **Model Accuracy: `93.75%`** (Golden 80 với Postgres thật). |
| **An toàn (Zero-Hallucination)** | Layer 1 chặn Prompt Injection & yêu cầu nguy hiểm vật lý; Layer 5 khóa chặt hãng/ngành hàng; Layer 7 **Hard Exact-Match Gate** cho mã lỗi. | **`0.00%` False-Sufficient** trên 10 mã lỗi giả (`0/10`); **`0%` Brand Cross-Contamination**; **`50/50 (100%)`** live multi-turn memory & **`24/24`** hard adversarial cases. |
| **Tốc độ (Low-Latency SSE)** | Nhánh Template (`GREETING`, `OOD`, `SAFE`, `CLARIFICATION`, `NOT_FOUND`) dùng **0 LLM call**; nhánh hợp lệ gọi **tối đa 1 LLM call**; SSE zero-buffering xuyên suốt Nginx → NestJS → React. | Template TTFT trung bình **`33.9 ms`** (p95 `35.7 ms`); LLM Stream live (`deepseek-flash`) TTFT trung bình **`1.28 s`** (so với `20.8–40.5 s` ở kiến trúc ReAct cũ). |
| **Khép kín & Bảo mật (HITL MCP)** | AI chỉ gợi ý `suggested_action: create_ticket` (không tự gọi tool ghi DB). User xác nhận trên UI → `ticket_confirmations` (`payload_hash`) → mutual auth **2 secret tách biệt** (`TICKET_DISPATCH_SECRET ≠ TICKET_CALLBACK_SECRET`) → internal MCP `execute_support_ticket` → `pg_advisory_xact_lock` sinh mã `TK-YYYYMMDD-NNN`. | Chống double-submit, chống sửa payload, chặn truy cập `/api/v1/internal/*` trả `404` tại Nginx, tách biệt hoàn toàn chat AI và `ticket_messages`. |

---

## 🏗️ Kiến trúc Hệ thống (5 Containers + 7-Layer Deterministic RAG)

```mermaid
flowchart LR
    User["Trình duyệt (Customer / Admin)"] -->|":8080 HTTP/SSE"| Nginx["Nginx Gateway (nginx:alpine)"]

    subgraph DockerNetwork["smart-cs-network"]
        Nginx -->|"/ & Vite Assets"| Fe["Frontend React 19 + Vite (:5173)"]
        Nginx -->|"/api/* (SSE no-buffer, 52MB upload)"| Be["Backend NestJS (:3000)"]
        Nginx -.->|"Chặn /api/v1/internal/* (404)"| Block["Internal Blocked"]

        Be <-->|"TypeORM + SQL"| Db[("PostgreSQL 16 + pgvector + FTS (:5432)")]
        Be <-->|"REST + SSE + Two-Secret Internal APIs"| Ai["AI Service FastAPI + LangGraph (:8000)"]
        Ai <-->|"asyncpg + SQLAlchemy + HNSW"| Db
        Ai -->|"OpenAI-compatible / Ollama"| Llm["LLM & Embedding Providers"]
    end
```

### Luồng xử lý AI 7 Tầng Tất định (`ai-service/`)
Sau khi đo lường thất bại ở kiến trúc ReAct + 4/5 MCP tools ban đầu (`11/12` ca điều hòa Panasonic thất bại do lệch mã `CS-XU9BKH-8` vs `CU/CS-XU9BKH-8`, TTFT `20.8–40.5s` — xem [`docs/benchmarks/baseline_react.json`](./docs/benchmarks/baseline_react.json)), toàn bộ luồng AI được tái cấu trúc thành **7 tầng tất định**:

1. **Layer 1 — Input Processor:** Chuẩn hóa NFKC, xóa zero-width, tạo bản song song không dấu (`folded_query`) + mở rộng viết tắt tiếng Việt, chặn 20 mẫu Prompt Injection & yêu cầu nguy hiểm vật lý.
2. **Layer 2 — Query Analyzer:** Phân loại 10 `IntentType`, trích xuất thực thể ưu tiên catalog, giải quyết lịch sử đa lượt (cửa sổ 6 lượt **chỉ đọc lượt user**, hỗ trợ slot-filling ngắn như `"pana"`, chặn nhiễm chéo ngành hàng).
3. **Layer 3 — Entity Resolver & Decision Engine:** Khớp chính xác + subcode + alias + fuzzy bất đối xứng (Brand auto-confirm `>= 0.88`, Model không bao giờ auto-confirm fuzzy); định tuyến theo 9 bậc ưu tiên (`QueryStrategy`).
4. **Layer 4 — Query Decomposer:** Tách tối đa `4` tác vụ con độc lập (`Q1..Q4`) cho câu hỏi so sánh nhiều model/hãng, nhiều mã lỗi hoặc lai kỹ thuật + bảo hành.
5. **Layer 5 — Catalog Selector:** Đồng bộ `CatalogMemoryIndex` qua `txid_current()` từ Backend, khóa cứng `selected_document_ids` đạt `retrieval_ready == True`, fail-closed khi lệch hãng/ngành hàng.
6. **Layer 6 — Hybrid Retriever & Reranker:** Chạy song song tối đa 4 nhánh (timeout `8s × 2` retries), kết hợp Vector Cosine HNSW (`iterative_scan=relaxed_order`) + PostgreSQL FTS `'simple'` + regex exact match, chấm điểm RRF và rerank tất định.
7. **Layer 7 — Evidence Validator & Synthesis:** Xác minh provenance & **Hard Exact-Match Gate** cho mã lỗi, phát hiện xung đột thời hạn bảo hành, trích `safety_warning` chỉ từ nguồn kỹ thuật; gọi LLM **đúng 1 lần** (hoặc **0 lần** qua Template Responder).

---

## 🗄️ Cơ sở dữ liệu (PostgreSQL 16 + pgvector — 9 Bảng)

Toàn bộ dữ liệu quan hệ, vector `vector(768)` (HNSW `m=16, ef_construction=64`), Full-Text Search `tsvector` (Trigger `'simple'` + GIN index) và metadata JSONB nằm chung trong 1 container PostgreSQL:

- **Quản trị & Danh mục:** `users` (`admin` / `user`), `products` (4 nhóm: `washing_machine`, `air_conditioner`, `fryer`, `network_device`).
- **Kho Tri thức (Chunk-First):** `knowledge_documents`, `document_chunks` (`ON DELETE CASCADE`, partial index cho chunk chưa embed).
- **Đa Hội thoại AI:** `chat_conversations`, `chat_messages` (lưu `citations`, `safety_warning`, `suggested_action`, `mcp_tool_logs`).
- **Hỗ trợ Kỹ thuật (HITL Two-Secret):** `ticket_confirmations` (bảng thứ 9 khóa `proposal_id` + `payload_hash`), `support_tickets` (`TK-YYYYMMDD-NNN` + `Idempotency-Key`), `ticket_messages` (thread trao đổi riêng giữa Admin & Khách hàng).

Chi tiết schema & migrations: xem [`docs/database/ERD.md`](./docs/database/ERD.md) và [`docs/database/migrations/`](./docs/database/migrations/).

---

## 📁 Cấu trúc Monorepo

```text
smart-cs-assistant/
├── nginx/                     # Reverse Proxy Gateway (chặn /internal/*, SSE no-buffer, 52MB upload, dynamic DNS)
├── frontend/                  # React 19 + TypeScript + Vite 8 + Tailwind CSS v4 + Zustand + React Query
│   └── src/                   # Auth/RBAC, Products, AdminDocuments (SSE+2.5s poll), Chat (custom SSE), Tickets (15s poll)
├── backend/                   # NestJS + TypeScript + TypeORM + PostgreSQL + Swagger
│   └── src/
│       ├── entities/          # 9 TypeORM entities & enums
│       ├── modules/           # auth, products, documents (+ catalog), conversations, chat, tickets (+ internal)
│       └── seed/              # Seed 10 sản phẩm thực tế (LG, Panasonic, Philips, ASUS) & tài khoản mẫu
├── ai-service/                # Python 3.12 + FastAPI + LangGraph + Internal MCP + SQLAlchemy/asyncpg
│   ├── app/
│   │   ├── api/               # /chat/stream, /ingest/trigger, /ingest/stream, /internal/document-catalog, /internal/tickets/execute
│   │   ├── core/              # hybrid_search.py (RRF), ingest_service.py (batch 32), telemetry, metrics
│   │   ├── mcp/               # Internal-only MCP_EXECUTION_REGISTRY (execute_support_ticket)
│   │   └── services/          # query_engine, entity_resolution, catalog, retrieval, evidence, orchestration, agents
│   ├── config/                # pipeline_tuning.yaml (ngưỡng RRF, fuzzy, timeouts)
│   └── tests/                 # Unit, pgvector integration, SSE contracts & eval datasets
├── contracts/                 # JSON Schema khóa hợp đồng ticket metadata (ticket-metadata.v1.schema.json)
├── docs/                      # SRS SP2, ERD, Benchmarks G1–G4, Tài liệu tổng hợp & thuyết trình
├── scripts/                   # ai_review.py (GitLab AI MR Reviewer), chat regression & seed scripts
├── tests/                     # Gateway smoke tests (smoke.mjs) & Ticket E2E smoke tests (smoke.py)
├── docker-compose.yml         # Khởi chạy trọn bộ 5 container
├── .github/workflows/         # GitHub Actions: CI (AI/Backend/Frontend) & Docker Build
└── .gitlab-ci.yml             # GitLab CI/CD (source pipeline)
```

---

## 🚀 Hướng dẫn Cài đặt & Chạy Hệ thống

### Yêu cầu môi trường
- **Docker Desktop** & **Docker Compose** (khuyến nghị chạy trọn gói)
- *(Tùy chọn khi chạy local)* **Node.js 20+** và **Python 3.12+**

### Cách 1: Chạy toàn bộ hệ thống bằng Docker Compose (Khuyến nghị)

1. **Tạo file `.env` từ mẫu:**
   ```bash
   cp .env.example .env
   ```
2. **Cấu hình các biến bắt buộc trong `.env`:**
   ```env
   POSTGRES_PASSWORD=postgres
   POSTGRES_PORT=5433

   # LLM & Embedding (hỗ trợ tách riêng EMBEDDING_API_KEY / EMBEDDING_BASE_URL trong ai-service/.env)
   OTHER_API_KEY=your-api-key-here
   OTHER_BASE_URL=https://api.shopaikey.com/v1
   OTHER_MODEL=gpt-4o-mini

   # Auth & Two-Secret Ticket Isolation (BẮT BUỘC 2 secret khác nhau)
   JWT_SECRET=your-strong-jwt-secret
   TICKET_DISPATCH_SECRET=random-dispatch-secret-1
   TICKET_CALLBACK_SECRET=random-callback-secret-2

   # Seed accounts (bắt buộc đổi khỏi "change-me")
   SEED_ADMIN_EMAIL=admin@smartcs.com
   SEED_ADMIN_PASSWORD=YourAdminPassword123!
   SEED_USER_PASSWORD=YourUserPassword123!
   ```
3. **Khởi chạy 5 container:**
   ```bash
   docker compose up --build -d
   ```
4. **Nạp dữ liệu mẫu (2 tài khoản + 10 sản phẩm điện máy):**
   ```bash
   docker compose exec backend npm run seed
   ```
5. **Truy cập ứng dụng:**
   - **Web App (qua Nginx Gateway — khuyến nghị):** `http://localhost:8080`
   - **Frontend dev direct:** `http://localhost:5173`
   - **Backend Swagger API Docs:** `http://localhost:3000/api/docs`
   - **AI Service OpenAPI Docs:** `http://localhost:8000/docs`

### Cách 2: Chạy từng Service Local (Dev Mode)

```bash
# 1. PostgreSQL + pgvector
docker compose up -d postgres

# 2. Backend (NestJS — port 3000)
cd backend && npm install && npm run seed && npm run start:dev

# 3. AI Service (FastAPI — port 8000)
cd ai-service && python -m venv .venv && pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# 4. Frontend (React + Vite — port 5173)
cd frontend && npm install && npm run dev
```

---

## 📡 API Endpoints chính

Chi tiết Request/Response & 5 sự kiện SSE chuẩn xem tại [`API_CONTRACT.md`](./API_CONTRACT.md) và [`contracts/ticket-metadata.v1.schema.json`](./contracts/ticket-metadata.v1.schema.json).

### Backend (`http://localhost:3000/api/v1` hoặc qua Gateway `http://localhost:8080/api/v1`)

| Method | Endpoint | Quyền | Mô tả |
| :--- | :--- | :--- | :--- |
| `POST` | `/auth/register`, `/auth/login` | Public | Đăng ký (`user`) / Đăng nhập JWT (có `ThrottlerGuard`) |
| `GET` | `/products`, `/products/:id` | Authenticated | Xem danh mục thiết bị điện máy |
| `POST`/`PATCH`/`DELETE` | `/products`, `/products/:id` | `admin` | Quản lý sản phẩm (`409` nếu trùng `modelCode` hoặc vướng Ticket) |
| `POST` | `/documents/upload` | `admin` | Upload PDF/DOCX (`<= 50MB`), chunk-first lưu DB thô & trả `202 Accepted` |
| `GET` | `/documents`, `/documents/:id/status` | `admin` | Liệt kê & polling trạng thái tài liệu tri thức |
| `GET` | `/documents/:id/progress-stream` | `admin` | SSE theo dõi tiến độ embedding real-time |
| `DELETE` | `/documents/:id` | `admin` | Xóa transaction tài liệu + cascade chunks + refresh catalog + unlink file |
| `GET`/`POST`/`PATCH`/`DELETE` | `/conversations`, `/conversations/:id/messages` | Owner | Quản lý đa hội thoại & lịch sử tin nhắn (chặn truy cập chéo `403/404`) |
| `POST` | `/chat/stream` | Authenticated | SSE Chat proxy zero-buffering (`conversation_meta`, `token`, `citation`, `safety_warning`, `suggested_action`, `done`) |
| `POST` | `/tickets/confirm` | `user` | Xác nhận tạo Ticket từ `proposal_id` (two-secret dispatch → internal MCP) |
| `POST` | `/tickets` | `user` | Tạo Ticket thủ công (bắt buộc UUID `Idempotency-Key`) |
| `GET`/`PATCH` | `/tickets`, `/tickets/:id`, `/tickets/:id/status` | `user` / `admin` | Danh sách, chi tiết & chuyển trạng thái tuyến tính (`open → in_progress → closed`) |
| `GET`/`POST` | `/tickets/:id/messages` | Owner / `admin` | Thread trao đổi riêng trên Ticket (tách khỏi chat AI) |

> **Lưu ý bảo mật:** Các route nội bộ `/api/v1/internal/document-catalog` và `/api/v1/internal/tickets/execute` chỉ dùng giữa Backend ↔ AI Service và bị **Nginx chặn trả `404`** ở public ingress.

---

## 🧪 Kiểm thử & Đánh giá Chất lượng

```bash
# AI Service (451+ pytest unit, pgvector integration & SSE contract tests)
cd ai-service
black --check app tests && isort --check-only app tests && flake8 app tests
pytest tests/ -v --cov=app

# Backend (34 Vitest spec & e2e files)
cd backend
npm run lint && npm run test && npm run build

# Frontend (16 Vitest + jsdom test files)
cd frontend
npm run lint && npm run test && npm run build
```

### Tóm tắt Kết quả Benchmark (`docs/benchmarks/`)

| Bộ đánh giá | Chỉ số nổi bật | Nguồn báo cáo |
| :--- | :--- | :--- |
| **Baseline ReAct cũ (22/11)** | `11/12` ca Panasonic thất bại; TTFT `20.8–40.5 s` | [`baseline_react.json`](./docs/benchmarks/baseline_react.json) |
| **Phase 3 Strategy (400 ca)** | Pass `98.25%` (`393/400`), Strategy `100%`, Brand Leak `0` | [`phase3_strategy_400_after_fixes_report.json`](./docs/benchmarks/phase3_strategy_400_after_fixes_report.json) |
| **Phase 3 Holdout (300 ca)** | Pass `96.67%` (`290/300`), Set Doc Recall `98.79%`, Brand Leak `0` | [`phase3_antibias_holdout_300_generalizable_hardening_report.json`](./docs/benchmarks/phase3_antibias_holdout_300_generalizable_hardening_report.json) |
| **Phase 4 Golden Gate (80 ca)** | Recall@5 `90.91%`, MRR@5 `84.85%`, Error-Code `100%`, False-Sufficient `0%` (`0/10`) | [`phase4_pipeline_report.md`](./docs/benchmarks/phase4_pipeline_report.md) |
| **Live Memory (50 ca) & Hard (24 ca)** | **`50/50 (100%)`** & **`24/24 (100%)`**, Template TTFT `33.9 ms`, LLM TTFT `1.28 s` | `conversation_memory_50` & `hard_adversarial_24` |

---

## 👥 Thành viên Dự án

| Mã TV | Họ và Tên | Vai trò | Phụ trách chính |
| :---: | :--- | :--- | :--- |
| **TV1** | **Nguyễn Quốc Hoàn** | Team Lead, AI/RAG Architect & DevOps | Kiến trúc hệ thống, AI Service (Decision Layer 7 tầng, Hybrid RRF, Internal MCP, Factory), Docker/Nginx, GitLab CI/CD & AI MR Reviewer |
| **TV2** | **Phạm Tất Đạt** | Backend Developer | NestJS, ERD 9 bảng & PostgreSQL/pgvector, PDF/DOCX Parser & Chunking, Document Catalog Sync, SSE Proxy, Two-Secret Tickets |
| **TV3** | **Trịnh Tiến Kiệt** | Frontend Developer | React 19 + TypeScript UI/UX, Auth/RBAC, Custom SSE Reader (`chatSse.ts`), `ChatMarkdown`/`TicketConfirmation`, Admin KB & Ticket Portal |
| **TV4** | **Thanh Hường** | Business Analyst, Doc Lead & Demo Lead | Sản phẩm 1 (Báo cáo sự cần thiết), Sản phẩm 2 (SRS, RTM, ERD/Sequence Diagrams), Điều phối kịch bản Live Demo |
| **TV5** | **Nguyễn Thị Anh Vi** | QA, AI Evaluator & AI Log Lead | Sản phẩm 3 (Nhật ký sử dụng AI), Dataset kiểm thử & đánh giá định lượng G1–G4, Kiểm thử E2E toàn hệ thống |

---

## 📖 Tài liệu Tham khảo trong Repo

- **[`API_CONTRACT.md`](./API_CONTRACT.md)** — Hợp đồng API REST & 5 sự kiện SSE chuẩn
- **[`docs/database/ERD.md`](./docs/database/ERD.md)** — Thiết kế lược đồ cơ sở dữ liệu & quy tắc khóa ngoại
- **[`docs/benchmarks/phase4_pipeline_report.md`](./docs/benchmarks/phase4_pipeline_report.md)** — Báo cáo nghiệm thu Gate G4 & RRF Grid Search
- **[`docs/SP2_Part1_Requirements.md`](./docs/SP2_Part1_Requirements.md)** & **[`docs/SP2_Part2_Architecture_Draft.md`](./docs/SP2_Part2_Architecture_Draft.md)** — Đặc tả yêu cầu (SRS/RTM) & sơ đồ kiến trúc
- **[`docs/QUICKSTART.md`](./docs/QUICKSTART.md)** & **[`GITFLOW.md`](./GITFLOW.md)** — Hướng dẫn phát triển local & quy trình GitFlow
