# Smart Customer Support & Knowledge Base

A microservices-based intelligent customer support system with AI-powered chatbot, knowledge base management, and automated ticket handling.

## 🏗️ Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Frontend  │────▶│   Backend   │────▶│ AI Service  │
│ React+Vite  │     │   NestJS    │     │   FastAPI   │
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

## 📁 Project Structure

```
smart-cs-assistant/
├── frontend/               # React + Vite + Tailwind CSS
│   ├── src/
│   │   ├── pages/         # Page components
│   │   ├── services/      # API services
│   │   └── types/         # TypeScript types
│   └── Dockerfile
├── backend/               # NestJS Backend
│   ├── src/
│   │   ├── database/      # Entities & migrations
│   │   ├── modules/       # Feature modules
│   │   └── main.ts
│   └── Dockerfile
├── ai-service/            # FastAPI AI Service
│   ├── src/
│   │   ├── agents/        # LangGraph agents
│   │   ├── mcp_server/    # MCP server
│   │   └── main.py
│   └── Dockerfile
├── docker-compose.yml     # Orchestration
└── docs/                  # Documentation
```

## 🚀 Phase 1: Minimal Working Skeleton (CURRENT)

### Implemented Features

✅ **Infrastructure**
- Docker Compose setup with all services
- PostgreSQL with pgvector extension
- Health checks for all services

✅ **Backend (NestJS)**
- Basic project structure
- TypeORM integration
- Products module with CRUD operations
- Swagger API documentation
- CORS configuration

✅ **Frontend (React)**
- Vite + React + TypeScript
- Tailwind CSS integration
- Product listing page
- API service layer

✅ **AI Service (FastAPI)**
- Health check endpoint
- MCP server foundation
- Ready for agent integration

### Quick Start

#### Prerequisites
- Docker & Docker Compose
- Node.js 20+ (for local development)
- Python 3.11+ (for local development)

#### Option 1: Docker (Recommended)

1. **Setup environment files**
   ```bash
   # Windows
   .\scripts\setup-dev.bat

   # Linux/Mac
   chmod +x scripts/setup-dev.sh
   ./scripts/setup-dev.sh
   ```

2. **Edit `.env` and add your API keys**
   ```env
   GOOGLE_API_KEY=your-key-here
   ```

3. **Start all services**
   ```bash
   docker-compose up --build
   ```

4. **Access the applications**
   - Frontend: http://localhost:5173
   - Backend API: http://localhost:3000/api/v1/products
   - Swagger Docs: http://localhost:3000/api/docs
   - AI Service: http://localhost:8000/docs

#### Option 2: Local Development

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
uv sync
uv run fastapi dev src/main.py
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

## 📚 API Endpoints

### Backend (Port 3000)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/health` | Health check |
| GET | `/api/v1/products` | List all products |
| GET | `/api/v1/products/:id` | Get product by ID |
| POST | `/api/v1/products` | Create new product |
| PATCH | `/api/v1/products/:id` | Update product |
| DELETE | `/api/v1/products/:id` | Delete product |

### AI Service (Port 8000)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check |
| POST | `/chat` | Chat with AI (coming in Phase 2) |

## 🧪 Testing the Setup

1. **Check health endpoints**
   ```bash
   curl http://localhost:3000/api/v1/health
   curl http://localhost:8000/health
   ```

2. **Create a test product**
   ```bash
   curl -X POST http://localhost:3000/api/v1/products \
     -H "Content-Type: application/json" \
     -d '{
       "modelCode": "LG-OLED55C3",
       "name": "LG C3 OLED 55 inch",
       "category": "tv",
       "description": "4K OLED Smart TV",
       "manufacturer": "LG"
     }'
   ```

3. **View products in frontend**
   - Open http://localhost:5173
   - You should see the product you just created

## 📖 Documentation

- [Architecture Overview](./docs/ARCHITECTURE.md) - Detailed system design
- [Development Guide](./docs/DEVELOPMENT.md) - Development workflows (coming soon)
- [API Documentation](http://localhost:3000/api/docs) - Swagger UI (when running)

## 🗓️ Development Roadmap

### Phase 1: Skeleton ✅ (Current - 1 week)
- [x] Project setup & Docker configuration
- [x] Basic backend with Products module
- [x] Basic frontend with product listing
- [x] Database integration
- [x] Health checks

### Phase 2: Core Features (2-3 weeks)
- [ ] Authentication & Authorization (TV2)
- [ ] Document management with vector store (TV1)
- [ ] AI Chat integration (TV1)
- [ ] Ticket management system (TV2)
- [ ] Admin dashboard (TV3)

### Phase 3: Advanced Features (2-3 weeks)
- [ ] RAG implementation
- [ ] Multi-language support
- [ ] Analytics dashboard
- [ ] Email notifications
- [ ] File attachments

### Phase 4: Production Ready (1-2 weeks)
- [ ] Performance optimization
- [ ] Security hardening
- [ ] Monitoring & logging
- [ ] CI/CD pipeline
- [ ] Production deployment

## 👥 Team

- **TV1 (AI Specialist)**: AI Service, RAG, Agent development
- **TV2 (Backend Developer)**: NestJS backend, APIs, business logic
- **TV3 (Frontend Developer)**: React frontend, UI/UX

## 📝 Contributing

See [DEVELOPMENT.md](./docs/DEVELOPMENT.md) for development guidelines.

## 📄 License

[Your License Here]

## 🆘 Troubleshooting

### Port already in use
```bash
# Check what's using the port
netstat -ano | findstr :3000

# Kill the process or change ports in docker-compose.yml
```

### Database connection issues
```bash
# Check if PostgreSQL is running
docker ps | grep postgres

# View logs
docker logs smart-cs-postgres
```

### Frontend not connecting to backend
- Check CORS settings in backend/src/main.ts
- Verify VITE_API_URL in frontend/.env
- Check network in docker-compose.yml

---

**Status**: Phase 1 Complete ✅ | **Next**: Phase 2 - Core Features
