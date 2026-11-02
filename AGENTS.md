# AGENTS.md — Hướng dẫn cho AI Coding Agent

> Repo: Smart CS Assistant — Hệ thống CSKH dùng RAG + MCP. Monorepo 3 service: `frontend/` (React), `backend/` (NestJS), `ai-service/` (FastAPI).
> Tổng quan kiến trúc & business logic: xem [`DESIGN.md`](./DESIGN.md). Chi tiết ERD/MCP schema/API contract: xem [`docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md`](./docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md).

## Cấu trúc project

```
smart-cs-assistant/
├── frontend/     # React 18 + TypeScript + Vite + Tailwind CSS, React Query, Zustand
├── backend/      # NestJS + TypeScript + TypeORM + PostgreSQL, JWT auth
├── ai-service/   # Python 3.11 + FastAPI + LangGraph + MCP SDK
└── docs/         # Specs, báo cáo, dataset
```

## Lệnh Build / Dev / Test / Lint

### Frontend (`cd frontend`)
```bash
npm install
npm run dev        # dev server (port 5173)
npm run build       # tsc -b && vite build
npm run lint         # oxlint
npm run test          # vitest run
```

### Backend (`cd backend`)
```bash
npm install
npm run start:dev    # NestJS watch mode (port 3000)
npm run build         # nest build
npm run lint            # oxlint src/ test/
npm run test              # vitest run
npm run test:e2e            # vitest run --config ./vitest.config.e2e.ts
npm run format                # prettier --write
```

### AI Service (`cd ai-service`)
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Từ root, dùng Makefile:
make test           # pytest ai-service/tests -v --cov=app
make lint             # flake8 + black --check + isort --check-only
make format             # black + isort
```

### Toàn hệ thống
```bash
docker-compose up --build   # chạy cả 4 container (frontend, backend, ai-service, postgres)
```

**Luôn chạy lint + test tương ứng của service đã sửa trước khi coi task hoàn thành.**

## Tech Stack & Convention chính

| Layer | Stack | Convention |
| :--- | :--- | :--- |
| Frontend | React 18 + Vite + Tailwind, React Query, Zustand | Trang trong `src/pages/`, API client trong `src/services/`, type trong `src/types/` |
| Backend | NestJS + TypeORM + PostgreSQL + Swagger + JWT (`@nestjs/jwt`, `passport-jwt`) | Module pattern NestJS (`src/modules/<feature>/`), Entity trong `src/database/entities/`. Giữ nguyên TypeORM decorator-style |
| AI Service | FastAPI + LangGraph + LangChain + MCP SDK | REST endpoint trong `app/api/`, agent/service trong `app/services/`, MCP tools trong `app/mcp/` |
| LLM/Embedding | Factory Pattern — `AgentService`/`BaseEmbeddingService` (`ai-service/app/services/base.py`), LLM impl qua `llm_factory.py` (provider `ollama`/`google`/`other`, `other` = endpoint OpenAI-compatible mặc định shopaikey.com), Embedding impl qua `embedding.py` (`GoogleEmbeddingService`, `OllamaEmbeddingService`) | Chọn qua `.env`: `LLM_PROVIDER` (`ollama`\|`google`\|`other`), `EMBEDDING_PROVIDER` (`ollama`\|`google`). Không đổi provider giữa kỳ nếu đã có data embedding (dimension cố định `vector(768)`) |
| Database | PostgreSQL 16 + pgvector, 1 container | Bảng chung `document_chunks` (metadata JSONB) cho mọi loại tài liệu |
| Async | Node.js async/await trong NestJS | Không dùng Redis/BullMQ (quy mô demo không cần) |

## Quyết định kiến trúc đã chốt (không tự ý đổi)

- Auth: JWT, chỉ 2 role `admin`/`user`.
- Mã lỗi kỹ thuật: không tạo bảng riêng, tra cứu bằng Hybrid Search (keyword + vector) trên `document_chunks`.
- Câu hỏi ngoài phạm vi tài liệu: AI phải từ chối rõ ràng, không bịa (chống hallucination), gợi ý tạo Ticket.
- Tạo Support Ticket: Agent chỉ *gợi ý* (`suggested_action: create_ticket`), **không tự gọi tool tạo ticket**; phải có xác nhận của khách trên UI.
- Admin reply Ticket: thread riêng (`ticket_messages`), không gộp vào chat AI gốc.
- Nhận thông báo reply: polling đơn giản, không WebSocket/SSE riêng cho phần này.
- LangGraph Agent: 1 node ReAct/Tool-calling duy nhất bind tất cả MCP tools, không routing cứng nhiều node.

Toàn bộ decision log & trade-off đầy đủ: xem [`DESIGN.md`](./DESIGN.md) hoặc spec gốc.

## Git workflow

- Theo [`GITFLOW.md`](./GITFLOW.md).
- Không push trực tiếp lên `main`/`develop`; tạo branch + MR/PR.
- `.gitlab-ci.yml` chạy lint, test, AI MR Review — đảm bảo pass trước khi merge.

## Khi cần thêm context nghiệp vụ

- Business logic, ERD, MCP tool schema, API contract chi tiết: [`docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md`](./docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md)
- Kiến trúc tích hợp theo Phase: [`docs/superpowers/specs/2026-10-24-progressive-integration-architecture.md`](./docs/superpowers/specs/2026-10-24-progressive-integration-architecture.md)
- Phân công nhiệm vụ từng thành viên: [`core-docs/phân công.md`](./core-docs/ph%C3%A2n%20c%C3%B4ng.md)
