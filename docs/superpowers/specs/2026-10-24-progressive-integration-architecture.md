# Progressive Integration Architecture - Smart Customer Support & Knowledge Base

**Date**: 2026-10-24  
**Status**: Draft  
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
- **Auth**: JWT with 2 roles only — `admin` and `user` (no separate `support` role)
- **Support ticket workflow**: Simple — AI proposes the action, customer must confirm on the UI before the ticket is actually created; admin manages status manually (`open` → `in_progress` → `closed`); admin replies live in a dedicated thread per ticket (`ticket_messages`), separate from the AI chat conversation; customer receives replies via polling (no WebSocket)
- **Safety warnings**: Enforced via system prompt only, no mandatory post-check node — tracked as a known limitation for QA evaluation

See `docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md` for the full business-logic detail (flows, MCP tool schemas, data model, API contracts) this architecture spec aligns with.

---

## 2. System Architecture

### 2.1. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     FRONTEND (React + Tailwind)                 │
│  Port: 5173 (dev) / 80 (prod)                                  │
│  • Customer Chat Portal                                         │
│  • Admin Knowledge Base Dashboard                              │
└────────────────────────────┬────────────────────────────────────┘
                             │ HTTP REST API
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                  BACKEND (NestJS + TypeScript)                  │
│  Port: 3000                                                     │
│  • Orchestrator & Business Logic                               │
│  • Authentication & Authorization                               │
│  • Product, Document, Ticket Management                         │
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
│   │   │   ├── AdminDashboard.tsx
│   │   │   ├── CustomerChat.tsx
│   │   │   └── ProductList.tsx
│   │   ├── hooks/              # Custom React hooks
│   │   ├── services/           # API clients
│   │   ├── stores/             # Zustand stores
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
│   │   │   ├── products/       # Product management
│   │   │   ├── documents/      # Knowledge base documents
│   │   │   ├── tickets/        # Support tickets
│   │   │   ├── chat/           # Chat & AI integration
│   │   │   └── users/          # User management
│   │   ├── common/
│   │   │   ├── dto/            # Shared DTOs
│   │   │   ├── guards/         # Auth guards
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
-- Users table
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(50) NOT NULL DEFAULT 'user', -- 'admin', 'user' (only 2 roles, per brainstorming decision)
    full_name VARCHAR(255),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Products table
CREATE TABLE products (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_code VARCHAR(100) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    category VARCHAR(100) NOT NULL, -- 'washing_machine', 'air_conditioner', etc.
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
-- has a FK to this table — DDL must respect creation order (Postgres requires
-- the referenced table to exist before ADD/CREATE with a FK to it).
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
    role VARCHAR(50) NOT NULL, -- 'user', 'assistant', 'system'
    content TEXT NOT NULL,
    sources JSONB, -- Array of citation sources
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Support tickets table
-- Simplified workflow (per brainstorming decision): no assigned agent, no priority,
-- no auto-notification. Admin reviews list and updates status manually.
CREATE TABLE support_tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID REFERENCES chat_conversations(id), -- Chat conversation that produced this ticket
    user_id UUID REFERENCES users(id),
    product_id UUID REFERENCES products(id),
    error_code VARCHAR(50),
    issue_description TEXT NOT NULL,
    steps_already_tried TEXT, -- nullable: AI may not always capture this; see API note below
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
    embedding VECTOR(768), -- Google text-embedding-004 dimensions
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

#### Authentication

```typescript
POST /auth/register
Request: {
  email: string;
  password: string;
  fullName: string;
}
Response: {
  user: User;
  accessToken: string;
}

POST /auth/login
Request: {
  email: string;
  password: string;
}
Response: {
  user: User;
  accessToken: string;
}
```

#### Products (Phase 1)

```typescript
GET /products
Response: {
  data: Product[];
  total: number;
}

GET /products/:id
Response: Product

POST /products (Admin only)
Request: {
  modelCode: string;
  name: string;
  category: string;
  description?: string;
  manufacturer?: string;
}
Response: Product

interface Product {
  id: string;
  modelCode: string;
  name: string;
  category: string;
  description?: string;
  manufacturer?: string;
  createdAt: string;
  updatedAt: string;
}
```

#### Documents (Phase 2)

```typescript
POST /documents/upload (Admin only)
Content-Type: multipart/form-data
Request: {
  files: File[];
  productId: string;
  fileType: 'user_manual' | 'warranty_policy' | 'error_codes';
}
Response: {
  documents: KnowledgeDocument[];
}

GET /documents?productId=xxx&status=indexed
Response: {
  data: KnowledgeDocument[];
  total: number;
}

interface KnowledgeDocument {
  id: string;
  productId: string;
  fileName: string;
  fileType: string;
  status: 'pending' | 'processing' | 'indexed' | 'failed';
  indexedChunksCount: number;
  createdAt: string;
}
```

#### Chat (Phase 3-4)

```typescript
POST /chat/stream
Content-Type: text/event-stream
Request: {
  conversationId?: string;
  message: string;
}
Response: SSE stream
  event: token
  data: {"content": "Hello"}

  event: citation
  data: {"fileName": "manual.pdf", "pageNumber": 24, "docType": "user_manual"}

  event: suggested_action
  data: {"action": "create_ticket", "payload": {"productModel": "...", "errorCode": "E10", "issueDescription": "...", "stepsAlreadyTried": "..."}}

  event: done
  data: {"conversationId": "xxx", "messageId": "yyy", "fullResponse": "...", "safetyWarning": "..."}
  // `safetyWarning` is extracted by the Agent from its own generated response (e.g. the
  // sentence(s) matching the system-prompt-mandated safety-notice pattern), NOT produced
  // by a separate guardrail/post-check node (none exists — see Section 1 decision log and
  // Section "Known limitations"). If the LLM omits the warning in its text, this field will
  // be empty/null. Do not treat a non-empty value here as proof a guardrail enforced it.

  event: error
  data: {"message": "..."}

GET /chat/conversations
Response: {
  data: Conversation[];
  total: number;
}
```

Note: `productId` is no longer passed by the client — the Agent detects the product model via NLU from the message/conversation history.

#### Tickets

Authorization for all `/tickets*` endpoints: the caller's identity and role come from the
JWT (`req.user`), never from the request body.
- `GET /tickets`, `GET/POST /tickets/:id/messages`: a `user` may only read/write tickets
  where `support_tickets.user_id == req.user.id`; an `admin` may access any ticket.
- `PATCH /tickets/:id/status`: admin only.
- `POST /tickets/:id/messages`: `sender` is set from `req.user.role` server-side; it is
  never accepted as a client-supplied field (prevents a user from spoofing an admin reply).

```typescript
// Created only after the customer confirms the Agent's `suggested_action: "create_ticket"`
POST /tickets/confirm
Request: {
  conversationId: string;
  productModel: string;
  errorCode?: string;
  issueDescription: string;
  stepsAlreadyTried?: string;   // optional: the Agent may not always have this when the
                                 // customer confirms (e.g. they described symptoms but
                                 // skipped stating which steps they tried)
}
Response: SupportTicket

GET /tickets                 // admin: all tickets; user: own tickets only (see authorization note above)
Response: {
  data: SupportTicket[];
  total: number;
}

PATCH /tickets/:id/status (Admin only)
Request: { status: 'open' | 'in_progress' | 'closed' }
Response: SupportTicket

// Dedicated admin <-> customer thread per ticket (separate from the AI chat conversation)
POST /tickets/:id/messages
Request: { content: string }   // `sender` is NOT part of the request body — derived from JWT (see authorization note above)
Response: TicketMessage

GET /tickets/:id/messages    // polled by the customer for new admin replies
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
  stepsAlreadyTried?: string;   // optional — matches nullable `steps_already_tried` column; see POST /tickets/confirm note above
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
POST /embedding
Request: {
  texts: string[];
  model?: string; // default: 'google'
}
Response: {
  embeddings: number[][];
  dimensions: number;
  model: string;
}
```

#### Document Ingestion (Phase 3)

```typescript
POST /ingest/document
Request: {
  documentId: string;
  chunks: Array<{
    chunkIndex: number;
    content: string;
    metadata: {
      productModel: string;
      category: string;
      docType: string;
      pageNumber: number;
      fileName: string;
      sectionTitle?: string;
    };
  }>;
}
Response: {
  success: boolean;
  indexedCount: number;
  failedCount: number;
}
```

#### Search (Phase 3)

```typescript
POST /search/manuals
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
POST /chat/stream
Content-Type: text/event-stream
Request: {
  conversationId: string;
  message: string;
  history?: Array<{role: string; content: string}>;
}
Response: SSE stream (see event list in section 5.1 — includes `suggested_action` for ticket creation)
```

#### Ingest (Phase 3) — single shared table for all document types

Internal-only endpoint: reachable solely from `backend` over the Docker Compose internal
network (`ai-service:8000`). It must not be published on a host port in `docker-compose.yml`
and must not be exposed through any public ingress/reverse proxy — there is no end-user
auth on this endpoint, and it assumes the caller is the trusted Backend service.

```typescript
POST /ingest
Request: {
  documentId: string;
  chunks: Array<{ content: string; metadata: { productModel, category, docType, pageNumber, fileName, sectionTitle? } }>;
}
Response: { status: "success", chunksIndexed: number }
```

Both `user_manual` and `warranty_policy` chunks are stored in a single `document_chunks` table (distinguished via `metadata.docType`) rather than separate tables per type — decided for simplicity and easy extension to future document types.

---

## 6. Phase-by-Phase Implementation Roadmap

### **Phase 1: Minimal Working Skeleton (Week 1)**

**Goal**: All 4 services running together, basic health checks, one CRUD feature

**TV1 (AI Service Lead) - 3 days:**
- [ ] Refactor existing code to separate `api/` and `core/`
- [ ] Keep existing `/health` and `/api/v1/chat` endpoints working
- [ ] Update Dockerfile if needed
- [ ] Document AI Service API for TV2

**TV2 (Backend Developer) - 3 days:**
- [ ] Initialize NestJS project in `backend/` folder
- [ ] Setup TypeORM with PostgreSQL connection
- [ ] Create `products` and `users` entities (Phase 1 schema only)
- [ ] Implement Products CRUD module with Swagger docs
- [ ] Add CORS configuration for frontend (port 5173)
- [ ] Create `.env.example` with all required variables

**TV3 (Frontend Developer) - 3 days:**
- [ ] Initialize Vite + React + TypeScript project in `frontend/` folder
- [ ] Setup Tailwind CSS
- [ ] Create basic layout (Header, Sidebar, Main content area)
- [ ] Create Product List page that calls `GET /api/v1/products`
- [ ] Add simple product card UI

**TV1 (Docker Integration) - 1 day:**
- [ ] Update `docker-compose.yml` to include all 4 services
- [ ] Add PostgreSQL service with pgvector extension
- [ ] Ensure all services can communicate via internal network
- [ ] Write `README.md` setup instructions

**Deliverable**: Running `docker-compose up` shows all services healthy, frontend displays product list from backend.

---

### **Phase 2: Core Business Logic (Week 2-3)**

**Goal**: Complete CRUD for all entities, document upload (no AI processing yet)

**TV2 (Backend) - 5 days:**
- [ ] Implement remaining database schema (documents, tickets, conversations, messages)
- [ ] Create Document Upload API (accept PDF/DOCX, save to disk, create DB record)
- [ ] Create Ticket CRUD module
- [ ] Create Conversation/Message CRUD module
- [ ] Add JWT authentication
- [ ] Add role-based guards (admin vs customer)

**TV3 (Frontend) - 5 days:**
- [ ] Create Admin Dashboard with tabs (Products, Documents, Tickets)
- [ ] Implement drag-and-drop file upload UI
- [ ] Create Ticket management table with filters
- [ ] Add authentication pages (Login, Register)
- [ ] Setup React Query for API state management
- [ ] Setup Zustand for auth state

**TV1 (AI Service) - 2 days:**
- [ ] Implement `POST /api/v1/embedding` endpoint
- [ ] Implement `POST /api/v1/ingest/document` endpoint (store vectors in memory for now)
- [ ] Write unit tests for core embedding logic

**TV4 & TV5 (Reports):**
- [ ] Complete Product 1 (Necessity Report)
- [ ] Start collecting user manual dataset
- [ ] Begin AI Usage Log tracking

**Deliverable**: Admin can upload documents, create tickets, manage products. No AI processing yet.

---

### **Phase 3: RAG Pipeline & Vector Search (Week 3-4)**

**Goal**: Full document ingestion pipeline, semantic search working

**TV1 (AI Service) - 7 days:**
- [ ] Implement smart chunking strategy in `core/chunking_strategy.py`
- [ ] Connect to PostgreSQL pgvector for vector storage
- [ ] Implement hybrid search (vector + full-text) in `core/vector_search.py`
- [ ] Implement `POST /search/manuals` endpoint
- [ ] Add metadata filtering (product model, category, doc type)
- [ ] Add citation tracking (return page numbers, file names)

**TV2 (Backend) - 7 days:**
- [ ] Connect document upload to AI Service ingestion pipeline
- [ ] Implement simple async/await processing in NestJS (no Redis/BullMQ — decided sufficient for the 15-25 document scale of this assignment)
- [ ] Update document status (pending → processing → indexed) via `status`/`progress` columns, polled by the frontend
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
- [ ] Implement a single LangGraph Agent node (ReAct/tool-calling) bound to all 4 MCP tools — no separate hard-coded intent-classification node (decided: more flexible, fewer LLM round-trips)
- [ ] Integrate MCP tools (`search_user_manuals`, `lookup_error_code` using hybrid search, `check_warranty_policy`, `create_support_ticket`)
- [ ] Add safety guardrails via system prompt (mandatory safety warnings are prompt-driven only, no post-check node — tracked as a known limitation)
- [ ] Implement out-of-scope handling: when retrieval similarity is below threshold, explicitly decline to answer and suggest creating a ticket
- [ ] Implement product-model detection via NLU from the question/conversation history (no manual dropdown)
- [ ] Implement `create_support_ticket` as a *suggested action* only — the Agent returns `suggested_action: "create_ticket"` with a prepared payload; it must NOT call the tool directly. The actual ticket is created only after the customer confirms on the UI (`POST /tickets/confirm` on the Backend)
- [ ] Implement SSE streaming endpoint
- [ ] Add conversation history management
- [ ] Implement LLM & Embedding Provider as a Factory Pattern (`BaseLLMProvider`/`BaseEmbeddingProvider` with `ShopaikeyProvider` and `OllamaProvider` implementations, switchable via `.env`)
- [ ] Optional: Setup MCP stdio server

**TV2 (Backend) - 5 days:**
- [ ] Implement SSE proxy from AI Service to Frontend
- [ ] Save conversation history to database
- [ ] Extract citations from AI responses and store separately
- [ ] Implement `POST /tickets/confirm` — creates the ticket only after customer confirmation of the Agent's `suggested_action`
- [ ] Implement ticket thread endpoints (`POST`/`GET /tickets/:id/messages`) for the dedicated admin↔customer thread, separate from the AI chat conversation
- [ ] Add rate limiting for chat endpoint

**TV3 (Frontend) - 5 days:**
- [ ] Create streaming chat interface with typing effect
- [ ] Display safety warnings prominently
- [ ] Show citation tags inline with responses
- [ ] Render a confirmation button when the Agent returns `suggested_action: "create_ticket"`; only call `/tickets/confirm` after the customer clicks it
- [ ] Build the "My Tickets" page with a dedicated reply thread per ticket, polling for new admin replies
- [ ] Add quick prompts UI (common error codes)
- [ ] Polish customer portal UI (no product-selector dropdown needed — the AI detects the product model via NLU)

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
      test: ["CMD", "curl", "-f", "http://localhost:3000/api/health"]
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
    volumes:
      - ./frontend/src:/app/src  # Hot reload
```

**Usage**:
```bash
# Development
docker-compose -f docker-compose.yml -f docker-compose.dev.yml up

# Production
docker-compose up -d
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

# 4. Edit .env with your API keys
# Required:
#   GOOGLE_API_KEY=your-key
#   POSTGRES_PASSWORD=strong-password
#   JWT_SECRET=random-secret

# 5. Start all services
docker-compose -f docker-compose.yml -f docker-compose.dev.yml up
```

### 8.3. TV1 (AI Service) Local Development

```bash
cd ai-service

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run locally (or use Docker)
python -m app.main

# Run tests
pytest tests/ -v
```

### 8.4. TV2 (Backend) Local Development

```bash
cd backend

# Install dependencies
npm install

# Run database migrations
npm run migration:run

# Run in development mode
npm run start:dev

# Run tests
npm run test

# Generate Swagger docs
# Available at http://localhost:3000/api/docs
```

### 8.5. TV3 (Frontend) Local Development

```bash
cd frontend

# Install dependencies
npm install

# Run development server
npm run dev

# Build for production
npm run build

# Preview production build
npm run preview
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
  it('/products (GET)', () => {
    return request(app.getHttpServer())
      .get('/api/v1/products')
      .expect(200)
      .expect((res) => {
        expect(res.body).toHaveProperty('data');
        expect(Array.isArray(res.body.data)).toBe(true);
      });
  });
});

// test/documents.service.spec.ts
describe('DocumentsService', () => {
  it('should upload and process document', async () => {
    const result = await service.uploadDocument(mockFile, 'product-id');
    expect(result.status).toBe('pending');
  });
});
```

### 9.3. Frontend (TV3)

```typescript
// src/components/__tests__/ProductList.test.tsx
import { render, screen } from '@testing-library/react';
import ProductList from '../ProductList';

test('renders product list', async () => {
  render(<ProductList />);
  const products = await screen.findAllByRole('listitem');
  expect(products.length).toBeGreaterThan(0);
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
| LangGraph complexity underestimated | Medium | Keep workflow simple initially (single Agent node); iterate |
| Docker memory issues on GitLab CI | Medium | Optimize Docker images; use build cache |

---

## 11. Success Criteria

### Phase 1 (Week 1)
- [ ] All 4 services running via `docker-compose up`
- [ ] Frontend can fetch products from backend
- [ ] Backend can connect to PostgreSQL
- [ ] AI Service `/health` endpoint responds

### Phase 2 (Week 2-3)
- [ ] Admin can upload PDF files
- [ ] Document records created in database
- [ ] Tickets can be created and listed
- [ ] Authentication working (JWT)

### Phase 3 (Week 3-4)
- [ ] Uploaded PDFs are chunked and embedded
- [ ] Vector search returns relevant results
- [ ] Search results include citations (file + page)
- [ ] Precision@5 > 80% on test dataset

### Phase 4 (Week 4-5)
- [ ] Streaming chat interface working
- [ ] AI responds to error code questions
- [ ] Safety warnings displayed
- [ ] Tickets can be created from chat
- [ ] End-to-end latency < 5 seconds

### Final (Week 5)
- [ ] All 3 reports completed
- [ ] Demo video recorded
- [ ] GitLab CI/CD pipeline passing
- [ ] System runs on fresh machine with `docker-compose up`

---

## 12. Next Steps

1. **TV1**: Review this spec, provide feedback on AI Service refactoring
2. **All**: Review database schema and API contracts
3. **Team Lead**: Get approval on this design document
4. **All**: Begin Phase 1 implementation after approval

---

## Appendix A: Environment Variables

```bash
# .env.example

# Database
POSTGRES_PASSWORD=postgres
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/smart_cs_db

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

# Ports (for local development)
BACKEND_PORT=3000
FRONTEND_PORT=5173
AI_SERVICE_PORT=8000
POSTGRES_PORT=5432
```

---

## Appendix B: GitLab CI/CD Pipeline (Phase 5)

```yaml
# .gitlab-ci.yml (TV1 will create this)

stages:
  - lint
  - test
  - build
  - ai-review

lint-backend:
  stage: lint
  image: node:20
  script:
    - cd backend
    - npm ci
    - npm run lint

lint-frontend:
  stage: lint
  image: node:20
  script:
    - cd frontend
    - npm ci
    - npm run lint

lint-ai-service:
  stage: lint
  image: python:3.11
  script:
    - cd ai-service
    - pip install ruff
    - ruff check app/

test-backend:
  stage: test
  image: node:20
  services:
    - postgres:16
  script:
    - cd backend
    - npm ci
    - npm run test

test-ai-service:
  stage: test
  image: python:3.11
  script:
    - cd ai-service
    - pip install -r requirements.txt
    - pytest tests/

ai-mr-review:
  stage: ai-review
  image: python:3.11
  only:
    - merge_requests
  script:
    - bash scripts/ai-mr-review.sh
```

---

**Document Status**: Ready for Team Review  
**Next Action**: Team approval → Begin Phase 1 implementation
