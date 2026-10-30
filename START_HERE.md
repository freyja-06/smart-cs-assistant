# 🎉 Phase 1 Complete - Getting Started Guide

**Status**: ✅ Ready to Run  
**Date**: 2026-10-24  
**Commit**: `666f3a5` - Phase 1 Implementation

---

## What You Have Now

A **fully working skeleton** of your Smart CS Assistant with:

✅ **NestJS Backend** - Products API with CRUD operations  
✅ **React Frontend** - Product listing page with Tailwind CSS  
✅ **FastAPI AI Service** - Health check ready for Phase 2  
✅ **PostgreSQL + pgvector** - Database ready for RAG  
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

### 2. Add Your API Key

Edit `.env` file:
```env
OTHER_API_KEY=your-actual-api-key-here
OTHER_BASE_URL=https://api.shopaikey.com/v1
OTHER_MODEL=gpt-4o-mini
```

Hoặc dùng Ollama local (không cần API key): set `LLM_PROVIDER=ollama`.

### 3. Start Everything

```bash
docker-compose up --build
```

Wait ~2 minutes for all services to start.

### 4. Test It Works

**Open these URLs:**

- 🌐 Frontend: http://localhost:5173
- 📚 Backend API Docs: http://localhost:3000/api/docs
- 🤖 AI Service Docs: http://localhost:8000/docs

**Seed initial database (2 accounts + 10 products):**
Requires PostgreSQL running with `DATABASE_URL` configured. Note that products routes now require authentication.
`SEED_ADMIN_PASSWORD` must be set in `backend/.env` first (required, no default). Admin email is configurable via `SEED_ADMIN_EMAIL` (defaults to `admin@smartcs.com`).

Accounts created:
- Admin: `admin@smartcs.com` (or configured `SEED_ADMIN_EMAIL`, password from `SEED_ADMIN_PASSWORD`)
- User: `user1@smartcs.com` / `User@123456` (password configurable via `SEED_USER_PASSWORD`)

```bash
# Windows
.\scripts\seed-products.bat

# Linux/Mac
chmod +x scripts/seed-products.sh
./scripts/seed-products.sh
```

Log in and refresh http://localhost:5173 to view products!

---

## 📁 Project Structure

```
smart-cs-assistant/
├── frontend/           # React + Vite + Tailwind
│   ├── src/
│   │   ├── pages/     # ProductList.tsx (✅ Working)
│   │   ├── services/  # API layer
│   │   └── types/     # TypeScript types
│   └── Dockerfile
│
├── backend/           # NestJS + TypeORM
│   ├── src/
│   │   ├── database/
│   │   │   └── entities/
│   │   │       ├── product.entity.ts (✅ Complete)
│   │   │       └── user.entity.ts (Ready for Phase 2)
│   │   └── modules/
│   │       └── products/  (✅ Full CRUD)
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
│   │   └── 2026-10-24-progressive-integration-architecture.md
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

### TV1 (You - AI Specialist)

**Your workspace**: `ai-service/`

**You can start Phase 2 immediately:**

1. **Document Embedding** (Week 2)
   - Implement `POST /api/v1/embedding` endpoint
   - Accept document text, return vector embeddings
   - Use Ollama embeddings (`nomic-embed-text`, local, no API key)

2. **Vector Storage** (Week 2)
   - Create pgvector table for document chunks
   - Implement semantic search function
   - Test similarity search queries

3. **RAG Pipeline** (Week 2-3)
   - Build document chunking logic
   - Implement retrieval function
   - Create LangGraph agent for chat

**Your API endpoints** (what backend will call):
```python
POST /api/v1/embedding        # Create embeddings
POST /api/v1/search           # Semantic search
POST /api/v1/chat             # AI chat endpoint
GET  /api/v1/documents/{id}   # Get document
```

### TV2 (Backend Developer)

**Their workspace**: `backend/`

**They can start:**

1. **Authentication Module** (Week 2)
   - JWT-based login/register
   - Password hashing with bcrypt
   - Auth guards for protected routes

2. **Documents Module** (Week 2-3)
   - Upload PDF/DOCX files
   - Store metadata in PostgreSQL
   - Send to AI Service for embedding

3. **Tickets Module** (Week 2-3)
   - CRUD for support tickets
   - Status management (open, in_progress, closed)
   - Assign to agents

**Example pattern** (already working in Products):
```typescript
// backend/src/modules/documents/documents.module.ts
// Copy the structure from products.module.ts
// Just replace "Product" with "Document"
```

### TV3 (Frontend Developer)

**Their workspace**: `frontend/`

**They can start:**

1. **Authentication Pages** (Week 2)
   - Login page
   - Register page
   - Protected routes

2. **Admin Dashboard** (Week 2-3)
   - Sidebar navigation
   - Product management (edit/delete)
   - Document upload interface

3. **Chat Widget** (Week 3)
   - Floating chat button
   - Chat interface
   - Message history

**Example pattern** (already working):
```typescript
// frontend/src/pages/ProductList.tsx shows how to:
// 1. Fetch data from API
// 2. Handle loading/error states
// 3. Display in a responsive grid
```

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

**Create a product:**
```bash
curl -X POST http://localhost:3000/api/v1/products \
  -H "Content-Type: application/json" \
  -d '{
    "modelCode": "TEST-123",
    "name": "Test Product",
    "category": "tv",
    "description": "Test description",
    "manufacturer": "Test Manufacturer"
  }'
```

**List all products:**
```bash
curl http://localhost:3000/api/v1/products
```

### Database Access

```bash
# Connect to PostgreSQL
docker exec -it smart-cs-postgres psql -U postgres -d smart_cs_db

# Inside psql:
\dt                      # List tables
SELECT * FROM products;  # View products
SELECT * FROM pg_extension WHERE extname = 'vector';  # Check pgvector
\q                       # Exit
```

---

## 🔧 Common Commands

### Start/Stop Services

```bash
# Start all services
docker-compose up

# Start in background
docker-compose up -d

# Stop all services
docker-compose down

# Restart a specific service
docker-compose restart backend

# View logs
docker-compose logs -f backend
```

### Development Mode (Without Docker)

**Backend:**
```bash
cd backend
npm install
npm run start:dev  # Runs on port 3000
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev  # Runs on port 5173
```

**AI Service:**
```bash
cd ai-service
uv sync
uv run fastapi dev src/main.py  # Runs on port 8000
```

---

## 📚 Documentation

**Must-read for team:**
- [QUICKSTART.md](./docs/QUICKSTART.md) - Detailed setup for each role
- [Architecture Spec](./docs/superpowers/specs/2026-10-24-progressive-integration-architecture.md) - Full system design
- [PHASE1_CHECKLIST.md](./docs/PHASE1_CHECKLIST.md) - Verification steps

**API Documentation** (when running):
- Backend Swagger: http://localhost:3000/api/docs
- AI Service FastAPI: http://localhost:8000/docs

---

## 🎓 Next Steps for You (TV1)

### Immediate (This Week)

1. **Test the skeleton:**
   ```bash
   docker-compose up
   ```

2. **Share with team:**
   ```bash
   git push origin develop
   ```
   Tell TV2 and TV3 to pull and run setup scripts

3. **Plan Phase 2 tasks:**
   - Review `docs/PHASE1_CHECKLIST.md` → "Next Steps (Phase 2)"
   - Assign specific features to each team member
   - Set up daily standup schedule

### Week 2 Goals (Your Focus)

**Task 1: Document Embedding API** (2-3 days)
```python
# ai-service/src/main.py

@app.post("/api/v1/embedding")
async def create_embedding(text: str):
    # Use Ollama embeddings (local, no API key)
    embeddings = embed_model.encode(text)
    return {"embeddings": embeddings.tolist()}
```

**Task 2: Vector Storage** (2-3 days)
```sql
-- Create table for document chunks
CREATE TABLE document_chunks (
    id SERIAL PRIMARY KEY,
    document_id INT,
    content TEXT,
    embedding vector(768),  -- pgvector type
    metadata JSONB
);

-- Create index for similarity search
CREATE INDEX ON document_chunks 
USING ivfflat (embedding vector_cosine_ops);
```

**Task 3: Semantic Search** (1-2 days)
```python
@app.post("/api/v1/search")
async def semantic_search(query: str, top_k: int = 5):
    query_embedding = embed_model.encode(query)
    # Find similar chunks using pgvector
    results = await db.execute(
        "SELECT * FROM document_chunks "
        "ORDER BY embedding <=> $1 LIMIT $2",
        query_embedding, top_k
    )
    return results
```

---

## 🆘 Troubleshooting

### "Port already in use"
```bash
# Check what's using the port
netstat -ano | findstr :3000

# Kill it or change port in docker-compose.yml
```

### "Cannot connect to database"
```bash
# Check if PostgreSQL is running
docker ps | grep postgres

# View logs
docker logs smart-cs-postgres
```

### "Frontend shows blank page"
```bash
# Check browser console for errors
# Verify backend is running: http://localhost:3000/api/v1/health
# Check VITE_API_URL in frontend/.env
```

### "AI Service won't start"
```bash
# Check LLM_PROVIDER / OTHER_API_KEY (hoặc Ollama) in .env
docker-compose logs ai-service
```

---

## ✨ Success Metrics

✅ **Infrastructure**: All 4 services running  
✅ **Backend**: Products API working  
✅ **Frontend**: Products displaying  
✅ **Database**: pgvector installed  
✅ **Team**: Can develop independently  

**Phase 1 Status: COMPLETE** 🎉

---

## 📞 Team Communication

Before starting Phase 2:

1. **Schedule a team meeting** to review this implementation
2. **Demonstrate** the working skeleton
3. **Assign** specific Phase 2 tasks
4. **Set up** daily standups (15 min)
5. **Agree on** Git workflow (feature branches, code review)

---

## 🎯 Your Next Command

```bash
# Push to GitLab so team can access
git push origin develop

# Then share this with your team:
# "Phase 1 is complete! Pull the latest develop branch and run .\scripts\setup-dev.bat"
```

**You're ready to build Phase 2!** 🚀

## 6. API Contracts giữa các Service

### 6.1. Backend ↔ AI Service

```
POST /api/v1/ingest
  body: { document_id, chunks: [{ content, metadata }] }
  response: { status: "success", chunks_indexed: number }

POST /api/v1/chat/stream        (SSE)
  body: { conversation_id, message, history: [...] }
  response (SSE events):
    event: token              data: { content: string }
    event: citation           data: { file_name, page_number, doc_type }
    event: suggested_action   data: { action: "create_ticket", payload: {...} }
    event: done                data: { full_response, safety_warning }
    event: error                data: { message }
```

### 6.2. Frontend ↔ Backend

```
POST   /auth/login, /auth/register
GET    /products, POST /products                      (admin)
POST   /documents/upload                                (admin, multipart)
GET    /documents/:id/status                            (polling progress)
GET    /documents                                       (admin, list + filter theo product)
POST   /chat/stream                                      (forward SSE từ AI Service)
GET    /conversations/:id/messages
POST   /tickets/confirm                                  (khách xác nhận tạo ticket từ suggested_action)
GET    /tickets                                           (admin: tất cả, user: chỉ của mình)
PATCH  /tickets/:id/status                                (admin)
POST   /tickets/:id/messages                              (thread reply: admin & user)
GET    /tickets/:id/messages                              (polling cho user xem reply mới)
```


---

**Questions?** Check `docs/QUICKSTART.md` or the architecture spec at `docs/superpowers/specs/`.
