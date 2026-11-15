# Progressive Integration Architecture - Smart Customer Support & Knowledge Base

**Date**: 2026-10-24  
**Status**: Approved & Synchronized  
**Owner**: TV1 (Team Lead)  
**Approach**: Progressive Integration (Approach 1)

---

## 1. Executive Summary

This document specifies the architecture and implementation roadmap for integrating NestJS backend and React frontend with the existing FastAPI AI service. The system will provide intelligent customer support for e-commerce/appliance companies with RAG-powered knowledge base search.

**Design Philosophy**: Build incrementally with working software at each phase. Enable parallel development for TV1 (AI/RAG), TV2 (NestJS Backend), and TV3 (React Frontend).

**Key Decisions**:
- **Database**: PostgreSQL + pgvector extension (single container)
- **Communication**: HTTP/REST initially, optional MCP stdio upgrade in Phase 4
- **AI Service Structure**: Shared `core/` functions for both REST and future MCP
- **Frontend**: Vite + React 18 + TypeScript + Tailwind CSS
- **Backend**: NestJS + TypeScript + TypeORM (kept as-is from Phase 1, no switch to Prisma)
- **LLM & Embedding Provider**: Factory Pattern — switchable between `shopaikey` (OpenAI-compatible) and local Ollama via `.env` (`LLM_PROVIDER`, `EMBEDDING_PROVIDER`)
- **Error code lookup**: Hybrid search (keyword/structured match + vector semantic), no dedicated `error_codes` table
- **Document ingestion**: Simple async/await in NestJS, no Redis/BullMQ — adequate for the assignment's 15-25 document scale
- **Auth**: JWT with 2 roles only — `admin` and `user` (no separate `support` role). Note: `admin` can use all `user` use cases (view product catalog, open support chat at `/admin/chat`, ask AI assistant with citations & safety warnings for RAG testing) **except** confirming/creating support tickets (`POST /api/v1/tickets/confirm` is restricted to `user`).
- **Support ticket workflow**: Simple — AI proposes the action (`suggested_action: "create_ticket"`), customer (`user`) must confirm on the UI before the ticket is actually created; admin manages status manually (`open` → `in_progress` → `closed`); admin replies live in a dedicated thread per ticket (`ticket_messages`), separate from the AI chat conversation; customer receives replies via polling (no WebSocket)
- **Safety warnings**: Enforced via system prompt only, no mandatory post-check node — tracked as a known limitation for QA evaluation

See `docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md` for the full business-logic detail (flows, MCP tool schemas, data model, API contracts) this architecture spec aligns with.

---

## 2. System Architecture

### 2.1. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     FRONTEND (React + Tailwind)                 │
│  Port: 5173 (dev) / 80 (prod)                                  │
│  • Customer Chat Portal (/chat, /products, /tickets)            │
│  • Admin Knowledge Base & RAG Test Dashboard (/admin/*)         │
└────────────────────────────┬────────────────────────────────────┘
                             │ HTTP REST API (/api/v1/*)
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                  BACKEND (NestJS + TypeScript)                  │
│  Port: 3000                                                     │
│  • Orchestrator & Business Logic                               │
│  • Authentication & Authorization (JWT + RBAC)                  │
│  • Product (CRUD), Document, Ticket Management                  │
│  • SSE Streaming Proxy                                          │
└──────────────┬──────────────────────────┬───────────────────────┘
               │ TypeORM                  │ HTTP/REST (Phase 1-3)
               │                          │ MCP stdio (Phase 4)
               ▼                          ▼
┌──────────────────────────┐  ┌──────────────────────────────────┐
│   PostgreSQL + pgvector  │  │   AI SERVICE (FastAPI + Python)  │
│   Port: 5432             │  │   Port: 8000                     │
│   • Relational data      │  │   • RAG Pipeline                 │
│   • Vector embeddings    │  │   • LangGraph Agents             │
│   • Full-text search     │  │   • MCP Server (Phase 4)         │
└──────────────────────────┘  └──────────────────────────────────┘
```

### 2.2. Technology Stack

| Layer | Technology | Version | Responsibility |
|-------|-----------|---------|----------------|
| Frontend | React | 18+ | UI/UX |
| Frontend | Vite | 5+ | Build tool |
| Frontend | TypeScript | 5+ | Type safety |
| Frontend | Tailwind CSS | 3+ | Styling |
| Frontend | React Query | 5+ | API state management |
| Frontend | Zustand | 4+ | Client state management |
| Backend | NestJS | 10+ | REST API & orchestration |
| Backend | TypeScript | 5+ | Type safety |
| Backend | TypeORM | 0.3+ | ORM |
| Backend | class-validator | 0.14+ | DTO validation |
| AI Service | FastAPI | 0.104+ | REST API |
| AI Service | Python | 3.11+ | Runtime |
| AI Service | LangChain | 0.1+ | AI orchestration |
| AI Service | LangGraph | 0.0.40+ | Agent workflows |
| Database | PostgreSQL | 16+ | Relational data |
| Database | pgvector | 0.5+ | Vector storage |
| DevOps | Docker | 24+ | Containerization |
| DevOps | Docker Compose | 2.20+ | Multi-container orchestration |

---

## 3. Project Structure

### 3.1. Monorepo Layout

```
smart-cs-assistant/
├── frontend/                    # TV3 owns this
│   ├── src/
│   │   ├── components/
│   │   │   ├── common/         # Reusable components
│   │   │   ├── admin/          # Admin dashboard components
│   │   │   └── customer/       # Customer portal components
│   │   ├── pages/
│   │   │   ├── admin/
│   │   │   │   ├── AdminProducts.tsx
│   │   │   │   ├── AdminDocuments.tsx
│   │   │   │   └── AdminTickets.tsx
│   │   │   ├── CustomerChat.tsx
│   │   │   └── ProductList.tsx
│   │   ├── hooks/              # Custom React hooks
│   │   ├── services/           # API clients
│   │   ├── store/              # Zustand stores (authStore.ts)
│   │   ├── types/              # TypeScript types
│   │   ├── utils/              # Utilities
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── public/
│   ├── index.html
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── tailwind.config.js
│   └── postcss.config.js
│
├── backend/                     # TV2 owns this
│   ├── src/
│   │   ├── modules/
│   │   │   ├── auth/           # Authentication module
│   │   │   ├── products/       # Product management (Full CRUD)
│   │   │   ├── documents/      # Knowledge base documents
│   │   │   ├── tickets/        # Support tickets
│   │   │   ├── chat/           # Chat & AI integration
│   │   │   └── users/          # User management
│   │   ├── common/
│   │   │   ├── dto/            # Shared DTOs
│   │   │   ├── guards/         # Auth & Roles guards
│   │   │   ├── interceptors/   # HTTP interceptors
│   │   │   ├── filters/        # Exception filters
│   │   │   └── decorators/     # Custom decorators
│   │   ├── config/             # Configuration
│   │   ├── database/           # Database entities & migrations
│   │   │   ├── entities/
│   │   │   └── migrations/
│   │   ├── app.module.ts
│   │   └── main.ts
│   ├── test/
│   ├── package.json
│   ├── tsconfig.json
│   ├── nest-cli.json
│   └── .env.example
│
├── ai-service/                  # TV1 owns this (existing + refactored)
│   ├── app/
│   │   ├── api/                # REST API endpoints
│   │   │   └── v1/
│   │   │       ├── chat.py
│   │   │       ├── embedding.py
│   │   │       ├── search.py
│   │   │       └── health.py
│   │   ├── core/               # Business logic (shared by REST + MCP)
│   │   │   ├── embedding_service.py
│   │   │   ├── vector_search.py
│   │   │   ├── document_processor.py
│   │   │   ├── chunking_strategy.py
│   │   │   └── rag_pipeline.py
│   │   ├── services/           # LangGraph agents
│   │   │   └── agents/
│   │   │       ├── graph/
│   │   │       │   └── workflow.py
│   │   │       └── tools/
│   │   ├── mcp/                # MCP Server (Phase 4 only)
│   │   │   ├── server.py
│   │   │   └── tools/
│   │   │       ├── search_user_manuals.py
│   │   │       ├── lookup_error_code.py       (hybrid search)
│   │   │       ├── check_warranty_policy.py
│   │   │       └── create_support_ticket.py   (invoked only after customer UI confirmation)
│   │   ├── llm/                 # Factory Pattern: shopaikey / ollama providers
│   │   │   ├── base.py
│   │   │   ├── shopaikey_provider.py
│   │   │   ├── ollama_provider.py
│   │   │   └── factory.py
│   │   ├── embedding/           # Factory Pattern: shopaikey / ollama providers
│   │   │   ├── base.py
│   │   │   ├── shopaikey_provider.py
│   │   │   ├── ollama_provider.py
│   │   │   └── factory.py
│   │   ├── models/             # Pydantic models
│   │   └── main.py
│   ├── tests/
│   ├── requirements.txt
│   └── Dockerfile
│
├── docs/                        # TV4 & TV5 own this
│   ├── reports/
│   │   ├── product-1-necessity.md
│   │   ├── product-2-technical.md
│   │   └── product-3-ai-usage-log.md
│   ├── dataset/                # TV5 collects user manuals here
│   │   ├── manuals/
│   │   └── ground-truth.json
│   └── superpowers/
│       └── specs/
│
├── scripts/                     # TV1 creates CI/CD scripts
│   ├── ai-mr-review.sh
│   └── setup-dev.sh
│
├── docker-compose.yml           # TV1 maintains this
├── docker-compose.dev.yml       # Development overrides
├── .gitlab-ci.yml               # TV1 maintains this
├── .env.example                 # Shared environment template
├── Makefile                     # Common commands
└── README.md
```

### 3.2. AI Service Refactoring (TV1)

**Current structure** → **New structure**:

```
Before:                          After:
ai-service/                      ai-service/
├── app/                         ├── app/
│   ├── api/                     │   ├── api/v1/        (REST endpoints)
│   ├── services/                │   ├── core/          (Business logic - NEW!)
│   ├── core/                    │   ├── services/      (LangGraph agents)
│   └── utils/                   │   ├── mcp/           (MCP Server - Phase 4)
                                 │   ├── models/
                                 │   └── main.py
```

**Key principle**: Both REST endpoints and MCP tools call the same `core/` functions.

Example:
```python
# app/core/document_search.py
async def search_user_manuals(
    query: str, 
    product_model: str | None, 
    top_k: int = 5
) -> list[SearchResult]:
    """Shared business logic for manual search"""
    # Embedding + vector search + reranking
    ...

# app/api/v1/search.py (REST endpoint)
@router.post("/search/manuals")
async def search_manuals_endpoint(request: SearchRequest):
    results = await search_user_manuals(
        request.query, request.product_model, request.top_k
    )
    return results

# app/mcp/tools/search_manuals.py (MCP tool - Phase 4)
@mcp_tool("search_user_manuals")
async def search_manuals_tool(query: str, product_model: str = None):
    results = await search_user_manuals(query, product_model)
    return format_for_mcp(results)
```

---

## 4. Database Schema

### 4.1. Phase 1 Schema (Minimal - Week 1)

```sql
-- Role & Product Category ENUM types (synchronized with 8-table ERD & TypeORM Entities)
CREATE TYPE user_role_enum AS ENUM ('admin', 'user');
CREATE TYPE product_category_enum AS ENUM (
    'washing_machine',
    'air_conditioner',
    'fryer',
    'network_device',
    'refrigerator',
    'tv',
    'other'
);

-- Users table
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role user_role_enum NOT NULL DEFAULT 'user', -- 'admin', 'user' (only 2 roles, per brainstorming decision)
    full_name VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Products table
CREATE TABLE products (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_code VARCHAR(100) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    category product_category_enum NOT NULL, -- ENUM synchronized with ERD & Backend Entity
    description TEXT,
    manufacturer VARCHAR(255),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Health check only - other tables in Phase 2
```

### 4.2. Phase 2 Schema (Full - Week 2)

```sql
-- Knowledge documents table
CREATE TABLE knowledge_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID REFERENCES products(id) ON DELETE CASCADE,
    file_name VARCHAR(255) NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    file_type VARCHAR(50) NOT NULL, -- 'user_manual', 'warranty_policy', 'error_codes'
    file_size_bytes INTEGER,
    page_count INTEGER,
    status VARCHAR(50) DEFAULT 'pending', -- 'pending', 'processing', 'indexed', 'failed'
    indexed_chunks_count INTEGER DEFAULT 0,
    uploaded_by UUID REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Chat conversations table
-- NOTE: created before support_tickets because support_tickets.conversation_id
-- has a FK to this table — DDL must respect creation order.
-- Both 'user' and 'admin' (via /admin/chat) are stored in `users`, so `user_id` FK
-- seamlessly supports Admin testing RAG chat sessions.
CREATE TABLE chat_conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id),
    product_id UUID REFERENCES products(id),
    title VARCHAR(255),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Chat messages table
CREATE TABLE chat_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID REFERENCES chat_conversations(id) ON DELETE CASCADE,
    sender VARCHAR(50) NOT NULL, -- 'user', 'assistant' (chat_messages_sender_enum)
    content TEXT NOT NULL,
    citations JSONB DEFAULT '[]'::jsonb NOT NULL, -- Array of citation sources
    safety_warning TEXT, -- Safety warning message if dangerous actions detected
    suggested_action JSONB, -- Action suggestion: { action: "create_ticket", payload: {...} }
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Support tickets table
-- Simplified workflow (per brainstorming decision): no assigned agent, no priority,
-- no auto-notification. Admin reviews list and updates status manually.
CREATE TABLE support_tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_code VARCHAR(32) UNIQUE NOT NULL,
    conversation_id UUID REFERENCES chat_conversations(id), -- Chat conversation that produced this ticket
    user_id UUID REFERENCES users(id),
    product_id UUID REFERENCES products(id),
    product_model VARCHAR(100),
    error_code VARCHAR(50),
    subject VARCHAR(255) NOT NULL,
    issue_description TEXT NOT NULL,
    mcp_tool_logs JSONB DEFAULT '[]'::jsonb NOT NULL,
    status VARCHAR(50) DEFAULT 'open', -- 'open', 'in_progress', 'closed'
    created_by_ai BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Ticket messages table (dedicated admin <-> customer thread per ticket,
-- separate from the AI chat conversation; customer polls this for new replies).
-- `sender` must be derived server-side from the authenticated JWT — never
-- accepted from the request body — to prevent a user from spoofing an
-- 'admin' message. The handler must also verify the caller owns the ticket
-- (admin: any ticket; user: only tickets where ticket.user_id == jwt.userId).
CREATE TABLE ticket_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID REFERENCES support_tickets(id) ON DELETE CASCADE,
    sender VARCHAR(50) NOT NULL, -- 'admin', 'user' — set from req.user.role, not client input
    content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### 4.3. Phase 3 Schema (Vector Store - Week 3)

```sql
-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- Document chunks with vectors
CREATE TABLE document_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID REFERENCES knowledge_documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    embedding VECTOR(768), -- 768 dimensions
    metadata JSONB NOT NULL, -- {product_model, category, doc_type, page_number, file_name, section_title}
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- Create index for vector similarity search
    CONSTRAINT unique_chunk_per_document UNIQUE (document_id, chunk_index)
);

-- HNSW index for fast vector search
CREATE INDEX idx_document_chunks_embedding ON document_chunks 
USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

-- GIN index for metadata filtering
CREATE INDEX idx_document_chunks_metadata ON document_chunks USING GIN (metadata);

-- Full-text search index for hybrid search
CREATE INDEX idx_document_chunks_content_fts ON document_chunks 
USING GIN (to_tsvector('english', content));
```

### 4.4. Performance Estimates (pgvector)

**Hardware assumptions**: 4 CPU cores, 8GB RAM, SSD storage

| Operation | Scale | Expected Performance |
|-----------|-------|---------------------|
| Insert embedding | 1 vector | < 10ms |
| Batch insert | 100 vectors | < 500ms |
| Vector search (no index) | 5,000 chunks | 50-100ms |
| Vector search (HNSW index) | 5,000 chunks | 5-15ms |
| Vector search (HNSW index) | 100,000 chunks | 10-30ms |
| Hybrid search (vector + FTS) | 5,000 chunks | 20-50ms |
| Embedding generation (bottleneck) | 1 chunk | 50-200ms (API latency) |
| Full manual ingestion | 200 pages | 2-5 seconds |

**Conclusion**: pgvector is excellent for your scale (< 100k documents).

---

## 5. API Contracts

### 5.1. NestJS Backend → Frontend

**Base URL**: `http://localhost:3000/api/v1`

#### Authentication (`snake_case` Contract — Synchronized with `frontend/AUTH.md` & `authStore.ts`)

```typescript
export type Role = 'admin' | 'user';

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
}

export interface AuthResponse {
  access_token: string;
  token_type: 'bearer';
  user: User;
}

// 1. Register a new Customer account (always creates role = 'user')
// Returns HTTP 201 Created on success, HTTP 409 Conflict if email already exists.
POST /api/v1/auth/register
Request: {
  full_name: string;
  email: string;
  password: string;
}
Response (201): {
  id: string;
  email: string;
  full_name: string;
  role: 'user';
} // (or AuthResponse; Frontend triggers login() right after register())

// 2. Login (Customer or Admin)
// Frontend strictly validates: data.access_token && data.token_type === 'bearer' && isUser(data.user)
POST /api/v1/auth/login
Request: {
  email: string;
  password: string;
}
Response (200): AuthResponse
```

#### Products (Phase 1 — `camelCase` Contract — Synchronized with `frontend/src/types/product.ts`)

Backend TypeORM `Product` entity maps DB column `model_code` to JSON property `modelCode` (`created_at` → `createdAt`, `updated_at` → `updatedAt`).

```typescript
// Accessible by both authenticated 'user' (/products) and 'admin' (/admin/products)
GET /api/v1/products
Response: {
  data: Product[];
  total: number;
}

// Accessible by both authenticated 'user' and 'admin'
GET /api/v1/products/:id
Response: Product

// Admin only (@Roles('admin') -> returns 403 Forbidden if called by 'user')
POST /api/v1/products
Request: {
  modelCode: string;
  name: string;
  category: ProductCategory;
  description?: string;
  manufacturer?: string;
}
Response: Product

// Admin only (@Roles('admin') -> returns 403 Forbidden if called by 'user')
PATCH /api/v1/products/:id
Request: Partial<{
  modelCode: string;
  name: string;
  category: ProductCategory;
  description?: string;
  manufacturer?: string;
}>
Response: Product

// Admin only (@Roles('admin') -> returns 403 Forbidden if called by 'user')
DELETE /api/v1/products/:id
Response: void (HTTP 200 / 204)

export type ProductCategory =
  | 'washing_machine'
  | 'air_conditioner'
  | 'fryer'
  | 'network_device'
  | 'refrigerator'
  | 'tv'
  | 'other';

export interface Product {
  id: string;
  modelCode: string;
  name: string;
  category: ProductCategory;
  description?: string;
  manufacturer?: string;
  createdAt: string;
  updatedAt: string;
}
```

#### Documents (Phase 2)

```typescript
POST /api/v1/documents/upload (Admin only)
POST /api/v1/documents/upload (Admin only, multipart/form-data)
Content-Type: multipart/form-data
Request: FormData with 'file' (PDF/DOCX, max 50MB), 'docType', optional 'productId'
Response: KnowledgeDocument (status: 'pending', progress: 0) - HTTP 202 Accepted

GET /api/v1/documents/:id/status (Admin polling)
Response: {
  id: string;
  status: 'pending' | 'processing' | 'completed' | 'failed';
  progress: number;
  errorMessage?: string;
}

GET /api/v1/documents/:id/progress-stream (Admin only, SSE)
Response: SSE stream (events: started, progress, completed, error)

GET /api/v1/documents (Admin only)
Query: ?productId=xxx&docType=manual&status=completed
Response: {
  data: KnowledgeDocument[];
  total: number;
}

DELETE /api/v1/documents/:id (Admin only)
// Cascades clean removal of all child chunks in document_chunks (prevents orphan vector chunks)
// and unlinks local file from ./uploads/ via fs.promises.unlink safely in try/catch block.
Response: HTTP 204 No Content (or 200 OK)

GET /api/v1/documents/:id/download (Backlog)
// Stream original document binary for embedded viewer and citation jump-to-page
Response: File stream
```

#### Conversations (Multi-turn Context Management)

```typescript
GET /api/v1/conversations
// List conversations belonging to req.user.id, ORDER BY updated_at DESC
Response: ChatConversation[]

POST /api/v1/conversations
Request: { title?: string; productId?: string }
Response: ChatConversation

GET /api/v1/conversations/:id/messages
// Returns full message history with citations, safetyWarning, suggestedAction JSONB metadata. Enforces ownership (403/404).
Response: ChatMessage[]

PATCH /api/v1/conversations/:id
Request: { title: string }
Response: ChatConversation

DELETE /api/v1/conversations/:id
// Deletes conversation and cascades removal of all associated chat_messages
Response: HTTP 204 No Content
```

#### Chat (Phase 3-4 — Accessible by both `user` at `/chat` and `admin` at `/admin/chat`)

```typescript
POST /api/v1/chat/stream
// If conversationId is omitted, backend auto-creates a conversation with title from first 50 chars and emits conversation_meta event first.
// Fetches the 8-10 most recent messages for conversation history sent to ai-service.
// Zero-buffering proxy with X-Accel-Buffering: no. TTFT target < 2s.
Request: {
  conversationId?: string;
  message: string;
}
Response: SSE stream
  event: conversation_meta
  data: {"conversation_id": "xxx", "title": "50 chars..."}

  event: token
  data: {"content": "Hello"}

  event: citation
  data: {"citations": [{"file_name": "manual.pdf", "page_number": 24, "doc_type": "manual", "section_title": "...", "snippet": "..."}]}

  event: safety_warning
  data: {"safety_warning": "Ngắt nguồn điện trước khi thao tác..."}

  event: suggested_action
  data: {"action": "create_ticket", "payload": {"product_model": "...", "error_code": "E10", "issue_summary": "...", "mcp_tool_logs": [...]}}

  event: done
  data: {"status": "completed"}

  event: error
  data: {"message": "..."}
```

Note: `productId` is no longer passed by the client — the Agent detects the product model via NLU from the message/conversation history.

#### Tickets

Authorization for all `/api/v1/tickets*` endpoints: the caller's identity and role come from the
JWT (`req.user`), never from the request body.
- `POST /api/v1/tickets/confirm`: **Customer (`user`) only** — Admin does not create support tickets.
- `GET /api/v1/tickets`, `GET/POST /api/v1/tickets/:id/messages`: a `user` may only read/write tickets
  where `support_tickets.user_id == req.user.id`; an `admin` may access any ticket.
- `PATCH /api/v1/tickets/:id/status`: **Admin (`admin`) only**.
- `POST /api/v1/tickets/:id/messages`: `sender` is set from `req.user.role` server-side; it is
  never accepted as a client-supplied field (prevents a user from spoofing an admin reply).

```typescript
// Created ONLY after the customer ('user') confirms the Agent's `suggested_action: "create_ticket"`
POST /api/v1/tickets/confirm (Customer 'user' only)
Request: {
  conversationId: string;
  productModel: string;
  errorCode?: string;
  issueDescription: string;
  stepsAlreadyTried?: string;
}
Response: SupportTicket

GET /api/v1/tickets                 // admin: all tickets; user: own tickets only
Response: {
  data: SupportTicket[];
  total: number;
}

PATCH /api/v1/tickets/:id/status (Admin only)
Request: { status: 'open' | 'in_progress' | 'closed' }
Response: SupportTicket

// Dedicated admin <-> customer thread per ticket (separate from the AI chat conversation)
POST /api/v1/tickets/:id/messages
Request: { content: string }   // `sender` is derived from JWT (`req.user.role`)
Response: TicketMessage

GET /api/v1/tickets/:id/messages    // polled by the customer for new admin replies
Response: {
  data: TicketMessage[];
}

interface SupportTicket {
  id: string;
  conversationId?: string;
  userId: string;
  productId?: string;
  errorCode?: string;
  issueDescription: string;
  stepsAlreadyTried?: string;
  status: 'open' | 'in_progress' | 'closed';
  createdByAi: boolean;
  createdAt: string;
  updatedAt: string;
}

interface TicketMessage {
  id: string;
  ticketId: string;
  sender: 'admin' | 'user';
  content: string;
  createdAt: string;
}
```

### 5.2. NestJS Backend → AI Service

**Base URL**: `http://ai-service:8000/api/v1`

#### Embeddings (Phase 2)

```typescript
POST /api/v1/embedding
Request: {
  texts: string[];
  model?: string; // default: 'google' or 'ollama'
}
Response: {
  embeddings: number[][];
  dimensions: number;
  model: string;
}
```

#### Ingest (Phase 3) — Internal REST API (single shared table for all document types)

Internal-only endpoint: reachable solely from `backend` over the Docker Compose internal
network (`ai-service:8000`). Note: Document ingestion uses this internal REST API (`POST /api/v1/ingest/trigger` và `POST /api/v1/ingest`), **not** an MCP tool.

```typescript
// Luồng Chunk-first: Backend bóc tách và lưu các chunk thô vào DB trước,
// sau đó trigger AI Service chạy batch embedding R^768 bất đồng bộ.
POST /api/v1/ingest/trigger
Request: {
  document_id: string; // UUID của knowledge_documents
  total_chunks: number;
  metadata: {
    product_model?: string;
    category?: string;
    doc_type: string;
    file_name: string;
  };
}
Response: HTTP 202 Accepted
{
  status: "accepted",
  message: "Ingestion job started in background",
  document_id: string,
  stream_url: "/api/v1/ingest/stream/{document_id}",
  timestamp: string
}

// AI Service phát tiến độ batch embedding qua SSE
GET /api/v1/ingest/stream/{document_id}
Response: SSE stream (events: started, progress, completed, error)

// Legacy Direct Ingest (hỗ trợ tương thích ngược)
POST /api/v1/ingest
Request: {
  document_id?: string;
  chunks: Array<{
    chunk_index: number;
    content: string;
    metadata: Record<string, any>;
  }>;
}
Response: { status: "success", chunks_indexed: number }
```

Both `user_manual` and `warranty_policy` chunks are stored in a single `document_chunks` table (distinguished via `metadata.docType`) rather than separate tables per type.

#### Search (Phase 3)

```typescript
POST /api/v1/search/manuals
Request: {
  query: string;
  productModel?: string;
  category?: string;
  topK?: number; // default: 5
  searchType?: 'semantic' | 'hybrid'; // default: 'hybrid'
}
Response: {
  results: Array<{
    chunkId: string;
    content: string;
    score: number;
    metadata: {
      fileName: string;
      pageNumber: number;
      productModel: string;
      sectionTitle?: string;
    };
  }>;
}
```

#### Chat (Phase 4)

```typescript
POST /api/v1/chat/stream
Content-Type: text/event-stream
Request: {
  conversationId: string;
  message: string;
  history?: Array<{role: string; content: string}>;
}
Response: SSE stream (see event list in section 5.1 — includes `suggested_action` for ticket creation)
```

---

## 6. Phase-by-Phase Implementation Roadmap

### **Phase 1: Minimal Working Skeleton (Week 1)**

**Goal**: All 4 services running together, basic health checks, Auth & Products CRUD feature

**TV1 (AI Service Lead) - 3 days:**
- [ ] Refactor existing code to separate `api/` and `core/`
- [ ] Keep existing `/health` and `/api/v1/chat` endpoints working
- [ ] Update Dockerfile if needed
- [ ] Document AI Service API for TV2

**TV2 (Backend Developer) - 3 days:**
- [ ] Initialize NestJS project in `backend/` folder
- [ ] Setup TypeORM with PostgreSQL connection
- [ ] Create `products` and `users` entities (with `ENUM` types)
- [ ] Implement Auth module (`/api/v1/auth/login`, `/api/v1/auth/register`) returning `snake_case` payload (`access_token`, `token_type: 'bearer'`, `user`)
- [ ] Implement Products full CRUD module (`GET`, `POST`, `PATCH`, `DELETE /api/v1/products`) with JWT & Roles guards and Swagger docs
- [ ] Add CORS configuration for frontend (port 5173)
- [ ] Create `.env.example` with all required variables

**TV3 (Frontend Developer) - 3 days:**
- [ ] Initialize Vite + React + TypeScript project in `frontend/` folder
- [ ] Setup Tailwind CSS
- [ ] Create basic layout (`CustomerLayout`, `AdminLayout`, `ProtectedRoute`)
- [ ] Create Product List page (`/products`) and Admin Product CRUD page (`/admin/products`)
- [ ] Add Login & Register pages wired to `/api/v1/auth/*`

**TV1 (Docker Integration) - 1 day:**
- [ ] Update `docker-compose.yml` to include all 4 services
- [ ] Add PostgreSQL service with pgvector extension
- [ ] Ensure all services can communicate via internal network
- [ ] Write `README.md` setup instructions

**Deliverable**: Running `docker-compose up` shows all services healthy, frontend authenticates against backend and performs Products CRUD according to user role.

---

### **Phase 2: Core Business Logic (Week 2-3)**

**Goal**: Complete CRUD for all entities, document upload (no AI processing yet)

**TV2 (Backend) - 5 days:**
- [ ] Implement remaining database schema (documents, tickets, conversations, messages)
- [ ] Create Document Upload API (accept PDF/DOCX, save to disk, create DB record)
- [ ] Create Ticket CRUD module
- [ ] Create Conversation/Message CRUD module
- [ ] Verify JWT authentication and role-based guards (`admin` vs `user`)

**TV3 (Frontend) - 5 days:**
- [ ] Create Admin Dashboard with tabs (Products, Documents, Tickets, AI Chat Test at `/admin/chat`)
- [ ] Implement drag-and-drop file upload UI
- [ ] Create Ticket management table with filters
- [ ] Setup React Query for API state management
- [ ] Setup Zustand for auth state

**TV1 (AI Service) - 2 days:**
- [ ] Implement `POST /api/v1/embedding` endpoint
- [ ] Implement `POST /api/v1/ingest` endpoint
- [ ] Write unit tests for core embedding logic

**TV4 & TV5 (Reports):**
- [ ] Complete Product 1 (Necessity Report)
- [ ] Start collecting user manual dataset
- [ ] Begin AI Usage Log tracking

**Deliverable**: Admin can upload documents, manage tickets, manage products.

---

### **Phase 3: RAG Pipeline & Vector Search (Week 3-4)**

**Goal**: Full document ingestion pipeline, semantic search working

**TV1 (AI Service) - 7 days:**
- [ ] Implement smart chunking strategy in `core/chunking_strategy.py`
- [ ] Connect to PostgreSQL pgvector for vector storage
- [ ] Implement hybrid search (vector + full-text) in `core/vector_search.py`
- [ ] Implement `POST /api/v1/search/manuals` endpoint
- [ ] Add metadata filtering (product model, category, doc type)
- [ ] Add citation tracking (return page numbers, file names)

**TV2 (Backend) - 7 days:**
- [ ] Connect document upload to AI Service ingestion pipeline (`POST /api/v1/ingest`)
- [ ] Implement simple async/await processing in NestJS (no Redis/BullMQ)
- [ ] Update document status (`pending` → `processing` → `indexed`) via `status`/`progress` columns, polled by the frontend (`GET /api/v1/documents/:id/status`)
- [ ] Add progress tracking for admin UI
- [ ] Create search endpoint that calls AI Service
- [ ] Add error handling and retry logic

**TV3 (Frontend) - 7 days:**
- [ ] Show document processing status with progress bars
- [ ] Create search interface for testing RAG
- [ ] Display search results with citations (file name, page number)
- [ ] Add "View Source" modal to show chunk content
- [ ] Polish admin dashboard UI

**TV5 (QA):**
- [ ] Prepare ground truth dataset (30-50 questions)
- [ ] Start testing RAG accuracy (Precision@k, Recall@k)

**Deliverable**: Admin uploads PDF → System chunks + embeds + indexes → Search returns relevant results with citations.

---

### **Phase 4: Streaming Chat & LangGraph (Week 4-5)**

**Goal**: Complete chat interface with SSE streaming, LangGraph workflow

**TV1 (AI Service) - 7 days:**
- [ ] Implement a single LangGraph Agent node (ReAct/tool-calling) bound to all 4 MCP tools (`search_user_manuals`, `lookup_error_code`, `check_warranty_policy`, `create_support_ticket`)
- [ ] Add safety guardrails via system prompt
- [ ] Implement out-of-scope handling: when retrieval similarity is below threshold, explicitly decline to answer and suggest creating a ticket
- [ ] Implement product-model detection via NLU from the question/conversation history
- [ ] Implement `create_support_ticket` as a *suggested action* only — the Agent returns `suggested_action: "create_ticket"` with a prepared payload; it must NOT call the tool directly. The actual ticket is created only after the customer confirms on the UI (`POST /api/v1/tickets/confirm` on the Backend)
- [ ] Implement SSE streaming endpoint (`POST /api/v1/chat/stream`)
- [ ] Add conversation history management
- [ ] Implement LLM & Embedding Provider as a Factory Pattern (`BaseLLMProvider`/`BaseEmbeddingProvider` with `ShopaikeyProvider` and `OllamaProvider` implementations, switchable via `.env`)

**TV2 (Backend) - 5 days:**
- [ ] Implement SSE proxy from AI Service to Frontend (`POST /api/v1/chat/stream`)
- [ ] Save conversation history to database (`GET /api/v1/conversations/:id/messages`)
- [ ] Extract citations from AI responses and store separately
- [ ] Implement `POST /api/v1/tickets/confirm` — creates the ticket only after customer confirmation of the Agent's `suggested_action`
- [ ] Implement ticket thread endpoints (`POST`/`GET /api/v1/tickets/:id/messages`) for the dedicated admin↔customer thread
- [ ] Add rate limiting for chat endpoint

**TV3 (Frontend) - 5 days:**
- [ ] Create streaming chat interface with typing effect (shared for Customer at `/chat` and Admin at `/admin/chat`)
- [ ] Display safety warnings prominently
- [ ] Show citation tags inline with responses
- [ ] Render a confirmation button when the Agent returns `suggested_action: "create_ticket"` (for Customer role); only call `/api/v1/tickets/confirm` after the customer clicks it
- [ ] Build the "My Tickets" page with a dedicated reply thread per ticket, polling for new admin replies
- [ ] Add quick prompts UI (common error codes)

**TV4 & TV5:**
- [ ] Complete all 3 reports
- [ ] Finalize AI Usage Log
- [ ] Run final evaluation tests
- [ ] Prepare demo script and video

**Deliverable**: Full working system - Customer asks about error code → AI searches manuals → Returns step-by-step guide with safety warnings and citations.

---

## 7. Docker Compose Configuration

### 7.1. docker-compose.yml (Production)

```yaml
version: '3.8'

services:
  # PostgreSQL with pgvector
  postgres:
    image: pgvector/pgvector:pg16
    container_name: smart-cs-postgres
    environment:
      POSTGRES_DB: smart_cs_db
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-postgres}
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./scripts/init-db.sql:/docker-entrypoint-initdb.d/init-db.sql
    networks:
      - smart-cs-network
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres"]
      interval: 10s
      timeout: 5s
      retries: 5

  # AI Service (FastAPI)
  ai-service:
    build:
      context: ./ai-service
      dockerfile: Dockerfile
    container_name: smart-cs-ai-service
    environment:
      - DATABASE_URL=postgresql://postgres:${POSTGRES_PASSWORD:-postgres}@postgres:5432/smart_cs_db
      - GOOGLE_API_KEY=${GOOGLE_API_KEY}
      - OPENAI_API_KEY=${OPENAI_API_KEY}
    ports:
      - "8000:8000"
    volumes:
      - ./ai-service:/app
      - /app/.venv
    depends_on:
      postgres:
        condition: service_healthy
    networks:
      - smart-cs-network
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
      interval: 30s
      timeout: 10s
      retries: 3

  # Backend (NestJS)
  backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    container_name: smart-cs-backend
    environment:
      - NODE_ENV=production
      - DATABASE_URL=postgresql://postgres:${POSTGRES_PASSWORD:-postgres}@postgres:5432/smart_cs_db
      - AI_SERVICE_URL=http://ai-service:8000
      - JWT_SECRET=${JWT_SECRET:-change-me-in-production}
      - PORT=3000
    ports:
      - "3000:3000"
    volumes:
      - ./backend:/app
      - /app/node_modules
      - ./uploads:/app/uploads  # Persistent storage for uploaded files
    depends_on:
      - postgres
      - ai-service
    networks:
      - smart-cs-network
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:3000/api/v1/health"]
      interval: 30s
      timeout: 10s
      retries: 3

  # Frontend (React + Vite)
  frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile
    container_name: smart-cs-frontend
    environment:
      - VITE_API_URL=http://localhost:3000/api/v1
      - VITE_MOCK_AUTH=false
    ports:
      - "80:80"
    depends_on:
      - backend
    networks:
      - smart-cs-network
    restart: unless-stopped

networks:
  smart-cs-network:
    driver: bridge

volumes:
  postgres_data:
```

### 7.2. docker-compose.dev.yml (Development Override)

```yaml
version: '3.8'

services:
  ai-service:
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
    environment:
      - LOG_LEVEL=DEBUG

  backend:
    command: npm run start:dev
    environment:
      - NODE_ENV=development
    volumes:
      - ./backend/src:/app/src  # Hot reload

  frontend:
    command: npm run dev -- --host
    ports:
      - "5173:5173"  # Vite dev server
    environment:
      - VITE_API_URL=http://localhost:3000/api/v1
      - VITE_MOCK_AUTH=false
    volumes:
      - ./frontend/src:/app/src  # Hot reload
```

---

## 8. Developer Setup Guide

### 8.1. Prerequisites

- Docker Desktop 24+ with Docker Compose
- Node.js 20+ (for local development)
- Python 3.11+ (for local development)
- Git
- Code editor (VS Code recommended)

### 8.2. Initial Setup (All Developers)

```bash
# 1. Clone repository
git clone https://gitlab.com/freyja-06-group/smart-cs-assistant.git
cd smart-cs-assistant

# 2. Checkout develop branch
git checkout develop
git pull origin develop

# 3. Copy environment template
cp .env.example .env

# 4. Edit .env with your API keys and seed credentials
# Required:
#   POSTGRES_PASSWORD=strong-password
#   JWT_SECRET=random-secret
#   SEED_ADMIN_EMAIL=admin@smartcs.com
#   SEED_ADMIN_PASSWORD=Admin@123456
#   SEED_USER_PASSWORD=User@123456

# 5. Start all services
docker-compose -f docker-compose.yml -f docker-compose.dev.yml up
```

---

## 9. Testing Strategy

### 9.1. AI Service (TV1)

```python
# tests/test_core/test_embedding.py
def test_embedding_generation():
    service = EmbeddingService()
    texts = ["Error code E10", "Washing machine not draining"]
    embeddings = await service.generate_embeddings(texts)
    assert len(embeddings) == 2
    assert len(embeddings[0]) == 768

# tests/test_core/test_vector_search.py
def test_hybrid_search():
    results = await search_user_manuals(
        query="E10 error code",
        product_model="WM-2024",
        top_k=5
    )
    assert len(results) <= 5
    assert results[0].score > 0.7
```

### 9.2. Backend (TV2)

```typescript
// test/products.e2e-spec.ts
describe('ProductsController (e2e)', () => {
  it('/api/v1/products (GET)', () => {
    return request(app.getHttpServer())
      .get('/api/v1/products')
      .expect(200)
      .expect((res) => {
        expect(res.body).toHaveProperty('data');
        expect(Array.isArray(res.body.data)).toBe(true);
      });
  });
});
```

---

## 10. Risk Mitigation

| Risk | Impact | Mitigation |
|------|--------|------------|
| pgvector performance issues | High | Phase 3 benchmarking; acceptable for the assignment's < 100k chunk scale |
| API key quota exhausted / provider outage | High | LLM/Embedding Factory Pattern allows switching to local Ollama via `.env` without code changes |
| Embedding dimension mismatch when switching provider | Medium | Fixed at `vector(768)`; pick an Ollama model with matching output dim, or re-embed all documents if dimension changes |
| Safety warning omitted by LLM (prompt-only guardrail, no post-check) | Medium | Track omission rate in TV5's ground-truth evaluation; documented as a known limitation |
| AI misidentifies product model via NLU (no manual selector) | Medium | Cover near-duplicate model names in the ground-truth test set; documented as a known limitation |
| File upload size limits | Medium | Implement chunked upload; set 50MB limit |
| Simple async ingestion (no queue) overwhelmed by many concurrent uploads | Low | Acceptable at the 15-25 document scale of this assignment; admin re-uploads on failure |
| SSE streaming not working in production | Medium | Test early in Phase 4; fallback to polling |
| Team member blocked by dependencies | High | Clear API contracts in Phase 1; mock responses |

---

## 11. Success Criteria

### Phase 1 (Week 1)
- [ ] All 4 services running via `docker-compose up`
- [ ] Frontend authenticates via `/api/v1/auth/login` and `/api/v1/auth/register` (`snake_case` contract)
- [ ] Frontend fetches and manages products via `/api/v1/products` (`GET`, `POST`, `PATCH`, `DELETE`)
- [ ] Backend connects to PostgreSQL and seeds 2 accounts + 10 products
- [ ] AI Service `/health` endpoint responds

### Phase 2 (Week 2-3)
- [ ] Admin can upload PDF files
- [ ] Document records created in database
- [ ] Tickets can be created and listed
- [ ] Role-based access control enforced (`admin` vs `user`)

### Phase 3 (Week 3-4)
- [ ] Uploaded PDFs are chunked and embedded via `POST /api/v1/ingest`
- [ ] Vector search returns relevant results
- [ ] Search results include citations (file + page)
- [ ] Precision@5 > 80% on test dataset

### Phase 4 (Week 4-5)
- [ ] Streaming chat interface working for both Customer (`/chat`) and Admin (`/admin/chat`)
- [ ] AI responds to error code questions with citations and safety warnings
- [ ] Tickets can be confirmed and created from chat by Customer (`POST /api/v1/tickets/confirm`)
- [ ] End-to-end latency < 5 seconds

---

## Appendix A: Environment Variables

```bash
# .env.example

# Database
POSTGRES_PASSWORD=postgres
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/smart_cs_db

# Seed Accounts
SEED_ADMIN_EMAIL=admin@smartcs.com
SEED_ADMIN_PASSWORD=Admin@123456
SEED_USER_PASSWORD=User@123456

# AI Service
LLM_PROVIDER=shopaikey              # 'shopaikey' | 'ollama' (Factory Pattern switch)
EMBEDDING_PROVIDER=shopaikey        # 'shopaikey' | 'ollama'
SHOPAIKEY_API_KEY=your-shopaikey
OLLAMA_BASE_URL=http://ollama:11434 # Only needed when provider = 'ollama'
GOOGLE_API_KEY=your-google-api-key  # Optional, if routing through Gemini

# Backend
JWT_SECRET=change-me-in-production
JWT_EXPIRATION=7d
NODE_ENV=development
AI_SERVICE_URL=http://localhost:8000

# Frontend
VITE_API_URL=http://localhost:3000/api/v1
VITE_MOCK_AUTH=false

# Ports (for local development)
BACKEND_PORT=3000
FRONTEND_PORT=5173
AI_SERVICE_PORT=8000
POSTGRES_PORT=5432
```

---

**Document Status**: Synchronized with Codebase & Ready for End-to-End Integration