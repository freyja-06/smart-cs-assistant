# Quick Start Guide for Team Members

## 🎯 Getting Started in 5 Minutes

### Prerequisites Check
```bash
# Check Docker
docker --version
# Should show: Docker version 24.x or higher

# Check Docker Compose
docker-compose --version
# Should show: Docker Compose version 2.x or higher
```

### Step 1: Clone and Setup (2 minutes)

```bash
# Clone the repository
git clone https://gitlab.com/freyja-06-group/smart-cs-assistant.git
cd smart-cs-assistant

# Checkout develop branch
git checkout develop
git pull origin develop

# Run setup script
# Windows:
.\scripts\setup-dev.bat

# Linux/Mac:
chmod +x scripts/setup-dev.sh
./scripts/setup-dev.sh
```

### Step 2: Configure API Keys (1 minute)

Edit `ai-service/.env` and add your OpenAI-compatible API credentials:
```env
# LLM
OTHER_API_KEY=your-llm-api-key-here
OTHER_BASE_URL=https://api.shopaikey.com/v1
OTHER_MODEL=gpt-4o-mini

# DeepSeek reasoning: none | low | medium | high | max | xhigh
# Empty = provider default. none disables thinking mode.
LLM_REASONING_EFFORT=none

# Embedding (independent from the LLM)
EMBEDDING_API_KEY=your-embedding-api-key-here
EMBEDDING_BASE_URL=https://api.shopaikey.com/v1
```

Nếu bỏ trống `EMBEDDING_API_KEY`/`EMBEDDING_BASE_URL`, embedding sẽ fallback về `OTHER_*` kèm cảnh báo trong log.

Hoặc dùng Ollama local (không cần API key): set `LLM_PROVIDER=ollama`.

### Step 3: Start Everything (2 minutes)

```bash
docker-compose up --build
```

Wait for all services to start. You'll see:
```
✔ Network smart-cs-network           Created
✔ Container smart-cs-postgres        Started
✔ Container smart-cs-ai-service      Started
✔ Container smart-cs-backend         Started
✔ Container smart-cs-frontend        Started
```

### Step 4: Verify Everything Works

Open these URLs:
- Frontend: http://localhost:5173
- Backend API: http://localhost:3000/api/docs
- AI Service: http://localhost:8000/docs

## 📋 For Each Team Member

### TV1 (AI Specialist) - Python Development

Your workspace: `ai-service/`

**Local development (without Docker):**
```bash
cd ai-service

# Create virtual environment
python -m venv .venv

# Activate (Windows)
.venv\Scripts\activate

# Activate (Linux/Mac)
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run locally
python -m app.main
```

**Your endpoints:**
- Health: http://localhost:8000/health
- Docs: http://localhost:8000/docs

**Phase 1 Tasks:**
- ✅ Health check working
- Next: Implement embedding endpoint
- Next: Create vector search function

### TV2 (Backend Developer) - NestJS Development

Your workspace: `backend/`

**Local development (without Docker):**
```bash
cd backend

# Install dependencies
npm install

# Make sure PostgreSQL is running
# If using Docker:
docker run -d --name postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=smart_cs_db -p 5432:5432 pgvector/pgvector:pg16

# Run in watch mode
npm run start:dev
```

**Your endpoints:**
- Health: http://localhost:3000/api/v1/health
- Products: http://localhost:3000/api/v1/products
- Swagger: http://localhost:3000/api/docs

**Phase 1 Tasks:**
- ✅ Products CRUD complete
- Next: Add authentication module
- Next: Create documents module

### TV3 (Frontend Developer) - React Development

Your workspace: `frontend/`

**Local development (without Docker):**
```bash
cd frontend

# Install dependencies
npm install

# Run dev server
npm run dev
```

**Your app:**
- Dev server: http://localhost:5173

**Phase 1 Tasks:**
- ✅ Product listing page working
- Next: Create login page
- Next: Build admin dashboard layout

## 🛠️ Common Tasks

### Add Sample Products
```bash
# Windows
.\scripts\seed-products.bat

# Linux/Mac
chmod +x scripts/seed-products.sh
./scripts/seed-products.sh
```

### View Logs
```bash
# All services
docker-compose logs -f

# Specific service
docker-compose logs -f backend
docker-compose logs -f frontend
docker-compose logs -f ai-service
```

### Restart a Service
```bash
docker-compose restart backend
```

### Stop Everything
```bash
docker-compose down
```

### Clean Everything (including database)
```bash
docker-compose down -v
```

### Connect to Database
```bash
docker exec -it smart-cs-postgres psql -U postgres -d smart_cs_db
```

Useful SQL commands:
```sql
-- List tables
\dt

-- View products
SELECT * FROM products;

-- Check pgvector
SELECT * FROM pg_extension WHERE extname = 'vector';
```

## 🔧 Troubleshooting

### Port Already in Use
```bash
# Find what's using the port (Windows)
netstat -ano | findstr :3000

# Kill the process
taskkill /PID <process_id> /F

# Or change the port in docker-compose.yml
```

### Frontend Can't Connect to Backend
1. Check backend is running: http://localhost:3000/api/v1/health
2. Check CORS settings in `backend/src/main.ts`
3. Verify `frontend/.env` has correct API_URL

### Database Connection Failed
1. Check PostgreSQL is running: `docker ps | grep postgres`
2. Check DATABASE_URL in `backend/.env`
3. View logs: `docker-compose logs postgres`

### AI Service Not Starting
1. Check `LLM_PROVIDER` / `OTHER_API_KEY` (hoặc Ollama) in `.env`
2. View logs: `docker-compose logs ai-service`

## 📚 Development Workflow

### Creating a New Feature Branch
```bash
git checkout develop
git pull origin develop
git checkout -b feat/your-feature-name
```

### Committing Changes
```bash
git add .
git commit -m "feat: short description of your change"
git push origin feat/your-feature-name
```

### Creating a Merge Request
1. Go to GitLab
2. Create Merge Request from your branch to `develop`
3. Wait for review from Team Lead (TV1)

## 🎯 Phase 1 Deliverables

By end of Week 1, each team member should:

**TV1:**
- [ ] AI Service running with health check
- [ ] Documentation on AI endpoints ready

**TV2:**
- [ ] Products API fully working
- [ ] Swagger docs complete
- [ ] Database schema ready for Phase 2

**TV3:**
- [ ] Product listing page displaying data
- [ ] Basic layout and navigation ready
- [ ] Tailwind configured properly

## 🆘 Getting Help

- **Code issues**: Create GitLab issue with `bug` label
- **Questions**: Ask in team chat
- **Git problems**: See [GITFLOW.md](./GITFLOW.md)

---

**Ready to start?** Run `docker-compose up` and you're good to go! 🚀
