# Smart CS Assistant

AI-powered assistant system for Computer Science students.

## Documentation

- [CONTRIBUTING.md](CONTRIBUTING.md) - Quick start guide for Git workflow
- [docs/GITFLOW.md](docs/GITFLOW.md) - Detailed GitFlow workflow for team
- [docs/MCP-Integration-Guide.md](docs/MCP-Integration-Guide.md) - MCP integration guide

## Quick Start

### 1. Clone Repository

```bash
git clone https://gitlab.com/freyja-06-group/smart-cs-assistant.git
cd smart-cs-assistant
```

### 2. Checkout Develop Branch

```bash
git checkout develop
git pull origin develop
```

### 3. Setup AI Service

```bash
cd ai-service

# Create virtual environment
python -m venv .venv

# Activate virtual environment
# Windows:
.venv\Scripts\activate
# Linux/Mac:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your API keys

# Run service
python -m app.main
```

Service runs at: `http://localhost:8000`

### 4. Start Working

```bash
# Create new branch for your task
git checkout -b feat/feature-name

# Code, test, commit, push
git add .
git commit -m "feat: short description"
git push origin feat/feature-name

# Create Merge Request on GitLab
```

## Project Structure

```
smart-cs-assistant/
├── ai-service/           # Backend API service (FastAPI + LangChain)
│   ├── app/
│   │   ├── api/         # REST API endpoints
│   │   ├── services/    # Business logic & AI agents
│   │   ├── core/        # Core functionality
│   │   └── utils/       # Utilities
│   ├── tests/           # Unit tests
│   └── requirements.txt
├── docs/                # Documentation & reports
├── .gitignore
├── CONTRIBUTING.md
└── README.md
```

## Git Workflow

**Main Branches:**
- `main` - Stable version for demo and submission
- `develop` - Integration branch

**Working Branches:**
- `feat/*` - New features
- `fix/*` - Bug fixes
- `docs/*` - Documentation

**Rules:**
- Never push directly to `main` or `develop`
- Create Merge Request and wait for review
- Pull `develop` regularly to avoid conflicts

Details: [docs/GITFLOW.md](docs/GITFLOW.md)

## Tech Stack

**Backend (AI Service):**
- Framework: FastAPI
- AI/ML: LangChain, LangGraph
- LLM: OpenAI GPT, Anthropic Claude
- Testing: pytest

**Frontend:** TBD

## Development

### API Endpoints

```
GET  /health              # Health check
POST /api/v1/chat         # Chat with AI assistant
POST /api/v1/embedding    # Generate embeddings
```

API Documentation: `http://localhost:8000/docs` (when service is running)

### Testing

```bash
cd ai-service
pytest tests/
```

### Code Style

- Python: PEP8 (use `black` and `flake8`)
- Commit message format: `<type>: <description>`
  - Types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`

## Team

Freyja-06 Group - 5 members

## Support

- Issues: Create issue on GitLab
- Questions: Ask in group chat
- Git problems: See [docs/GITFLOW.md](docs/GITFLOW.md) Troubleshooting section

## License

MIT License - See [ai-service/LICENSE](ai-service/LICENSE)

---

Last Updated: 21/10/2026  
Version: 0.1.0 (Development)
