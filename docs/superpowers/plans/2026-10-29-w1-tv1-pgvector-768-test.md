# [W1-TV1-T1.3] document_chunks + pgvector 768 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cho ai-service đọc/ghi được vector 768 chiều vào bảng `document_chunks` do TypeORM của TV2 tạo, kèm bộ pytest chứng minh schema, factory provider và lưu bản ghi thật.

**Architecture:** Thêm một lớp SQLAlchemy 2.x async (`asyncpg` + `pgvector`) chỉ để map đúng bảng có sẵn — không tạo bảng, không migration, không DDL lúc khởi động. Embedding dùng factory `shopaikey` (OpenAI-compatible, `text-embedding-3-small`, `dimensions=768`) hoặc `ollama` (local). Test unit chạy offline; test tích hợp bị skip mặc định và chỉ chạy khi bật cờ + có PostgreSQL.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0 async, asyncpg, pgvector, langchain-openai/langchain-ollama, pytest + anyio, PostgreSQL 16 (`pgvector/pgvector:pg16`).

**Spec:** `docs/superpowers/specs/2026-10-26-business-logic-tech-stack-design.md` (mục Database & Embedding) + `docs/database/ERD.md` (schema `document_chunks`) + task brief T1.3.

## Global Constraints

- Bảng `document_chunks` thuộc quyền sở hữu của backend TypeORM. ai-service **chỉ map và read/write**, tuyệt đối không gọi `Base.metadata.create_all()`, không chạy migration, không `ALTER TABLE` lúc startup.
- Schema bắt buộc: `embedding vector(768) NOT NULL`, `metadata jsonb NOT NULL DEFAULT '{}'::jsonb`, `created_at timestamp without time zone NOT NULL DEFAULT now()`, `id uuid PK DEFAULT uuid_generate_v4()`.
- `DATABASE_URL` trong env có thể là `postgresql://...` (backend/docker-compose) — phải chuẩn hoá thành `postgresql+asyncpg://...` trước khi tạo engine.
- Provider mặc định cho embedding: `shopaikey` (dùng `OTHER_API_KEY`/`OTHER_BASE_URL`, model `text-embedding-3-small`, `dimensions=768`). Ollama vẫn giữ làm lựa chọn local.
- Không được thêm lại Google/Gemini/`GOOGLE_API_KEY` (đã gỡ ở task trước).
- Không commit API key thật; `ai-service/.env` là file local đã gitignore.
- Mọi thay đổi phải qua: `pytest tests/ -q`, `flake8 app tests`, `black --check app tests`, `isort --check-only app tests`.
- Branch làm việc: `feat/w1-tv1-pgvector-768-test`. MR title: `[W1-TV1-T1.3] Kết nối SQLAlchemy/pgvector document_chunks & test vector 768`.

## Trạng thái trước khi bắt đầu

Working tree hiện có thay đổi gỡ Google chưa commit. Trước khi tạo branch T1.3:

- Nếu thay đổi đó đã được merge vào `develop`: bỏ qua.
- Nếu chưa: commit + push lên `feat/w1-tv1-llm-embedding-factory` và tạo MR riêng, **hoặc** commit thành commit đầu tiên của branch T1.3 (không trộn nội dung gỡ Google vào các commit T1.3).

```bash
git fetch origin
git checkout develop
git pull origin develop
git checkout -b feat/w1-tv1-pgvector-768-test
docker compose up -d postgres               # chạy từ root repo; container phải healthy
cd ai-service
python -m pip install -r requirements.txt   # cần asyncpg==0.30.0, pgvector==0.3.6
```

Thêm vào `ai-service/.env` (file local, không commit):

```env
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/smart_cs_db
EMBEDDING_PROVIDER=shopaikey
SHOPAIKEY_EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIMENSIONS=768
```

Nếu `requirements.txt` chưa có `asyncpg`/`pgvector`, thêm 2 dòng đó ở Task 1.

> Trên Windows, thay `python` bằng `.\.venv\Scripts\python.exe` trong các lệnh pytest bên dưới.

---

### Task 1: Database config + async engine/session

**Files:**
- Create: `ai-service/app/core/database.py`
- Modify: `ai-service/app/config.py`
- Modify: `ai-service/requirements.txt` (chỉ nếu thiếu `asyncpg`, `pgvector`)
- Test: `ai-service/tests/test_database.py`

**Interfaces:**
- Consumes: `Settings` từ `app.config`.
- Produces:
  - `to_async_database_url(database_url: str) -> str`
  - `build_engine(database_url: str) -> AsyncEngine`
  - `build_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]`
  - `get_engine() -> AsyncEngine` (lazy singleton)
  - `get_session() -> AsyncIterator[AsyncSession]` (FastAPI dependency)

- [ ] **Step 1: Viết test fail cho URL normalization và engine**

```python
# ai-service/tests/test_database.py
import pytest
from app.core.database import build_engine, to_async_database_url


def test_normalizes_plain_postgresql_url():
    assert (
        to_async_database_url("postgresql://u:p@localhost:5432/smart_cs_db")
        == "postgresql+asyncpg://u:p@localhost:5432/smart_cs_db"
    )


def test_normalizes_postgres_short_scheme():
    assert (
        to_async_database_url("postgres://u:p@localhost:5432/db")
        == "postgresql+asyncpg://u:p@localhost:5432/db"
    )


def test_keeps_asyncpg_url_unchanged():
    url = "postgresql+asyncpg://u:p@localhost:5432/db"
    assert to_async_database_url(url) == url


@pytest.mark.anyio
async def test_build_engine_uses_asyncpg_driver():
    engine = build_engine("postgresql://u:p@localhost:5432/db")
    try:
        assert engine.url.drivername == "postgresql+asyncpg"
    finally:
        await engine.dispose()
```

- [ ] **Step 2: Chạy test để thấy fail**

Run: `cd ai-service && python -m pytest tests/test_database.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.database'`.

- [ ] **Step 3: Thêm `database_url` vào Settings và implement `app/core/database.py`**

`app/config.py` thêm vào nhóm Server/DB:

```python
database_url: str = "postgresql://postgres:postgres@localhost:5432/smart_cs_db"
```

`app/core/database.py` với các quy tắc:
- `to_async_database_url`: `postgresql://` và `postgres://` → `postgresql+asyncpg://`; URL đã có `+asyncpg` giữ nguyên.
- `build_engine`: `create_async_engine(to_async_database_url(url), pool_pre_ping=True)`.
- `build_sessionmaker`: `async_sessionmaker(engine, expire_on_commit=False)`.
- `get_engine`/`get_session`: cache engine/sessionmaker ở module-level (lazy) theo `get_settings().database_url`; `get_session` là async generator `yield session`.
- Không gọi `connect()`/tạo bảng ở import-time.

- [ ] **Step 4: Chạy test pass**

Run: `cd ai-service && python -m pytest tests/test_database.py -q`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add ai-service/app/config.py ai-service/app/core/database.py ai-service/tests/test_database.py ai-service/requirements.txt
git commit -m "feat(ai): add async SQLAlchemy engine and session for document_chunks"
```

---

### Task 2: ORM model map đúng bảng document_chunks của TypeORM

**Files:**
- Create: `ai-service/app/models/__init__.py`
- Create: `ai-service/app/models/base.py`
- Create: `ai-service/app/models/document_chunk.py`
- Test: `ai-service/tests/test_models.py`

**Interfaces:**
- Consumes: không.
- Produces:
  - `Base` (DeclarativeBase) từ `app.models.base`
  - `DocumentChunk` từ `app.models.document_chunk` với các field: `id`, `document_id`, `content`, `embedding`, `chunk_metadata`, `created_at`.

- [ ] **Step 1: Viết test offline kiểm tra mapping**

```python
# ai-service/tests/test_models.py
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB, UUID
from app.models.document_chunk import DocumentChunk

table = DocumentChunk.__table__


def test_table_name_matches_typeorm():
    assert table.name == "document_chunks"


def test_embedding_is_vector_768_not_null():
    column = table.c.embedding
    assert isinstance(column.type, Vector)
    assert column.type.dim == 768
    assert column.nullable is False


def test_metadata_column_uses_jsonb_and_python_alias():
    assert "chunk_metadata" in DocumentChunk.__mapper__.attrs
    assert "metadata" not in DocumentChunk.__mapper__.attrs
    column = table.c.metadata
    assert isinstance(column.type, JSONB)
    assert column.nullable is False


def test_id_is_uuid_primary_key_with_server_default():
    column = table.c.id
    assert isinstance(column.type, UUID)
    assert column.primary_key is True
    assert column.server_default is not None


def test_document_id_is_indexed_uuid_fk_column():
    column = table.c.document_id
    assert isinstance(column.type, UUID)
    assert column.nullable is False
```

- [ ] **Step 2: Chạy test để thấy fail**

Run: `cd ai-service && python -m pytest tests/test_models.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.models'`.

- [ ] **Step 3: Implement mapping**

`app/models/base.py`:

```python
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
```

`app/models/document_chunk.py` map đúng schema (giữ nguyên tên cột DB, dùng alias Python cho `metadata` vì `Base.metadata` là thuộc tính dành riêng của SQLAlchemy):

```python
import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()")
    )
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(768), nullable=False)
    chunk_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
```

- [ ] **Step 4: Chạy test pass**

Run: `cd ai-service && python -m pytest tests/test_models.py -q`
Expected: PASS (5 tests).

- [ ] **Step 5: Commit**

```bash
git add ai-service/app/models ai-service/tests/test_models.py
git commit -m "feat(ai): map document_chunks table with pgvector(768) and jsonb metadata"
```

---

### Task 3: Embedding factory shopaikey/ollama + test chuyển đổi provider

**Files:**
- Modify: `ai-service/app/config.py`
- Modify: `ai-service/app/services/embedding.py`
- Modify: `ai-service/app/core/dependencies.py`
- Test: `ai-service/tests/test_embedding_factory.py`

**Interfaces:**
- Consumes: `Settings`, `BaseEmbeddingService`.
- Produces:
  - `ShopaikeyEmbeddingService(settings)` — dùng `OpenAIEmbeddings`, model `settings.shopaikey_embedding_model`, `dimensions=settings.embedding_dimensions`.
  - `OllamaEmbeddingService(settings)` — giữ nguyên.
  - `build_embedding_service(settings: Settings) -> BaseEmbeddingService`
  - `get_embedding_service() -> BaseEmbeddingService` (DI cache, gọi factory)

- [ ] **Step 1: Viết test fail cho factory**

```python
# ai-service/tests/test_embedding_factory.py
import pytest
from app.config import Settings
from app.services.embedding import (
    OllamaEmbeddingService,
    ShopaikeyEmbeddingService,
    build_embedding_service,
)


def _settings(**overrides):
    return Settings(_env_file=None, **overrides)


def test_builds_shopaikey_service_with_768_dimensions():
    service = build_embedding_service(
        _settings(embedding_provider="shopaikey", other_api_key="test-key")
    )
    assert isinstance(service, ShopaikeyEmbeddingService)
    assert service.model_name == "text-embedding-3-small"
    assert service.embeddings.dimensions == 768


def test_builds_ollama_service_when_configured():
    service = build_embedding_service(_settings(embedding_provider="ollama"))
    assert isinstance(service, OllamaEmbeddingService)
    assert service.model_name == "nomic-embed-text"


def test_shopaikey_requires_api_key():
    with pytest.raises(ValueError, match="OTHER_API_KEY"):
        build_embedding_service(_settings(embedding_provider="shopaikey", other_api_key=""))
```

- [ ] **Step 2: Chạy test để thấy fail**

Run: `cd ai-service && python -m pytest tests/test_embedding_factory.py -q`
Expected: FAIL — `ImportError: cannot import name 'ShopaikeyEmbeddingService'`.

- [ ] **Step 3: Thêm settings và implement service/factory**

`app/config.py` thêm:

```python
# ── Embedding ────────────────────────────────────────
embedding_provider: Literal["shopaikey", "ollama"] = "shopaikey"
shopaikey_embedding_model: str = "text-embedding-3-small"
embedding_dimensions: int = 768
ollama_embedding_model: str = "nomic-embed-text"
```

`app/services/embedding.py`:
- Giữ nguyên `OllamaEmbeddingService.embed()`.
- Thêm `ShopaikeyEmbeddingService` cùng interface `embed()`; constructor raise `ValueError("OTHER_API_KEY must be set when embedding_provider=shopaikey")` nếu key rỗng; khởi tạo `OpenAIEmbeddings(model=..., api_key=settings.other_api_key, base_url=settings.other_base_url, dimensions=settings.embedding_dimensions)`; `self.model_name` = model name.
- Thêm `build_embedding_service(settings)`: `ollama` → `OllamaEmbeddingService`, còn lại → `ShopaikeyEmbeddingService`.

`app/core/dependencies.py`: `get_embedding_service()` trả `build_embedding_service(get_settings())`, giữ `@lru_cache`.

- [ ] **Step 4: Chạy test pass + các test cũ**

Run: `cd ai-service && python -m pytest tests/test_embedding_factory.py tests/test_chat.py tests/test_database.py tests/test_models.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add ai-service/app/config.py ai-service/app/services/embedding.py ai-service/app/core/dependencies.py ai-service/tests/test_embedding_factory.py
git commit -m "feat(ai): add shopaikey embedding provider and factory switch"
```

---

### Task 4: Test tích hợp — embed 768 chiều và lưu vào document_chunks

**Files:**
- Create: `ai-service/tests/test_pgvector_integration.py`
- Modify: `ai-service/pytest.ini`

**Interfaces:**
- Consumes: `build_embedding_service`, `build_engine`, `build_sessionmaker`, `DocumentChunk`.
- Produces: bằng chứng schema + insert/read thật; không thêm API production.

- [ ] **Step 1: Đăng ký marker và viết test tích hợp**

`ai-service/pytest.ini` thêm:

```ini
markers =
    hagent_live: gọi LLM thật (bật bằng RUN_LIVE_LLM_TESTS=1)
    integration: cần PostgreSQL và/hoặc API thật (bật bằng RUN_INTEGRATION_TESTS=1)
```

Test file:

```python
# ai-service/tests/test_pgvector_integration.py
import os
import uuid

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.core.database import build_engine, build_sessionmaker
from app.models.document_chunk import DocumentChunk
from app.services.embedding import build_embedding_service

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Bật RUN_INTEGRATION_TESTS=1 để chạy test cần PostgreSQL + API thật",
    ),
]


@pytest.fixture
async def db_engine():
    settings = get_settings()
    engine = build_engine(os.getenv("TEST_DATABASE_URL", settings.database_url))
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - phụ thuộc môi trường
        await engine.dispose()
        pytest.skip(f"PostgreSQL không kết nối được: {exc}")
    yield engine
    await engine.dispose()


@pytest.mark.anyio
async def test_schema_matches_typeorm(db_engine):
    query = text(
        """
        SELECT attname, format_type(atttypid, atttypmod)
        FROM pg_attribute
        WHERE attrelid = 'document_chunks'::regclass
          AND attname IN ('embedding', 'metadata', 'created_at')
        """
    )
    async with db_engine.connect() as conn:
        rows = dict((await conn.execute(query)).all())

    assert rows["embedding"] == "vector(768)"
    assert rows["metadata"] == "jsonb"
    assert rows["created_at"] == "timestamp without time zone"


@pytest.mark.anyio
async def test_embed_returns_768_dims_and_persists_chunk(db_engine):
    settings = get_settings()
    service = build_embedding_service(settings)

    result = await service.embed("Điều hoà không làm lạnh, mã lỗi E1 hiển thị trên remote.")
    vector = result["embedding"][0]

    assert len(vector) == 768
    assert result["dimensions"] == 768

    Session = build_sessionmaker(db_engine)
    email = f"tv1-test-{uuid.uuid4().hex}@example.com"

    async with Session() as session:
        user_id = None
        document_id = None

        try:
            user_id = (
                await session.execute(
                    text(
                        "INSERT INTO users (email, password_hash, full_name) "
                        "VALUES (:email, 'x', 'TV1 Test') RETURNING id"
                    ),
                    {"email": email},
                )
            ).scalar_one()
            document_id = (
                await session.execute(
                    text(
                        "INSERT INTO knowledge_documents "
                        "(doc_type, file_name, file_path, uploaded_by) "
                        "VALUES ('manual', 'test.pdf', '/tmp/test.pdf', :user_id) "
                        "RETURNING id"
                    ),
                    {"user_id": user_id},
                )
            ).scalar_one()

            chunk = DocumentChunk(
                document_id=document_id,
                content="Điều hoà không làm lạnh, mã lỗi E1.",
                embedding=vector,
                chunk_metadata={"doc_type": "manual", "product_model": "TEST-768"},
            )
            session.add(chunk)
            await session.commit()

            saved = await session.get(DocumentChunk, chunk.id)
            assert saved is not None
            assert len(saved.embedding) == 768
            assert saved.chunk_metadata == {"doc_type": "manual", "product_model": "TEST-768"}
        finally:
            await session.rollback()
            if document_id is not None:
                await session.execute(
                    text("DELETE FROM knowledge_documents WHERE id = :id"),
                    {"id": document_id},
                )
            if user_id is not None:
                await session.execute(
                    text("DELETE FROM users WHERE id = :id"), {"id": user_id}
                )
            await session.commit()
```

- [ ] **Step 2: Chạy test để thấy skip mặc định**

Run: `cd ai-service && python -m pytest tests/test_pgvector_integration.py -q`
Expected: `2 skipped` (chưa bật cờ).

- [ ] **Step 3: Chạy thật với PostgreSQL + shopaikey**

```powershell
cd ai-service
$env:RUN_INTEGRATION_TESTS = "1"
$env:TEST_DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/smart_cs_db"
python -m pytest tests/test_pgvector_integration.py -v
```

Expected: `2 passed` — schema đúng `vector(768)`/`jsonb`; 1 chunk được insert, đọc lại thấy vector 768 chiều và metadata JSONB.

- [ ] **Step 4: Commit**

```bash
git add ai-service/tests/test_pgvector_integration.py ai-service/pytest.ini
git commit -m "test(ai): verify pgvector 768 schema and document_chunks persistence"
```

---

### Task 5: Health check trả đúng model của provider đang cấu hình

**Files:**
- Modify: `ai-service/tests/test_health.py`
- (Không sửa production code — `app/api/health.py` đã đúng sau khi gỡ Google.)

**Interfaces:**
- Consumes: `GET /health`, `get_settings()`.
- Produces: test khẳng định model active.

- [ ] **Step 1: Bổ sung assertion vào test hiện có**

```python
from app.config import get_settings


@pytest.mark.anyio
async def test_health_reports_active_model(client):
    response = await client.get("/health")
    assert response.status_code == 200

    settings = get_settings()
    expected = (
        settings.ollama_model
        if settings.llm_provider == "ollama"
        else settings.other_model
    )
    assert response.json()["model"] == expected
```

- [ ] **Step 2: Chạy test**

Run: `cd ai-service && python -m pytest tests/test_health.py -q`
Expected: PASS (3 tests).

- [ ] **Step 3: Commit**

```bash
git add ai-service/tests/test_health.py
git commit -m "test(ai): assert health endpoint reports configured model"
```

---

### Task 6: Verify toàn bộ + tạo MR + chuẩn bị checkpoint

**Files:** không tạo file production; có thể cập nhật `docs/QUICKSTART.md` nếu cần ghi lệnh chạy integration test.

- [ ] **Step 1: Chạy full suite offline (CI sẽ chạy đúng lệnh này)**

```powershell
cd ai-service
python -m pytest tests/ -q
```

Expected: tất cả unit test PASS; các test `integration` và `hagent_live` SKIPPED.

- [ ] **Step 2: Chạy integration thật và lưu log vào MR**

```powershell
$env:RUN_INTEGRATION_TESTS = "1"
$env:TEST_DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/smart_cs_db"
python -m pytest tests/test_pgvector_integration.py -v
```

Expected: `2 passed`.

- [ ] **Step 3: Lint**

```powershell
flake8 app tests
black --check app tests
isort --check-only app tests
```

Expected: không lỗi.

- [ ] **Step 4: Push branch và tạo MR**

```bash
git push -u origin feat/w1-tv1-pgvector-768-test
```

MR title: `[W1-TV1-T1.3] Kết nối SQLAlchemy/pgvector document_chunks & test vector 768`

MR description gồm:
- Schema đã đối chiếu với TypeORM: `embedding vector(768)`, `metadata jsonb`, `created_at timestamp without time zone`.
- Kết quả pytest offline + integration (dán output).
- Cách chạy lại integration test.
- Ghi chú: bảng do TypeORM quản lý, ai-service không tạo/sửa schema.

- [ ] **Step 5: Chuẩn bị 5 câu hỏi Checkpoint Review**

1. Vì sao ai-service dùng SQLAlchemy thay vì TypeORM? → Python service, cần async ORM; chỉ map bảng có sẵn.
2. Làm sao chứng minh schema không lệch? → test `format_type` trả `vector(768)`, `jsonb`, `timestamp without time zone`.
3. Vì sao chọn 768 chiều? → cột DB cố định `vector(768)`; `text-embedding-3-small` gọi với `dimensions=768`.
4. Test có làm bẩn DB không? → tạo user/document/chunk với email unique, xoá document (CASCADE chunk) rồi xoá user trong `finally`.
5. CI không có PostgreSQL/API key thì sao? → unit test chạy offline; integration test skip qua `RUN_INTEGRATION_TESTS`; bằng chứng chạy thật dán trong MR.

---

## Review Focus

- **URL DB sai driver** (`postgresql://` từ backend/compose): engine asyncpg sẽ lỗi khi connect — Task 1 test `to_async_database_url` + `engine.url.drivername`.
- **Schema lệch âm thầm** (ai-service map sai kiểu cột): test `format_type` trong Task 4 là nguồn sự thật, không tin ORM khai báo.
- **`metadata` là tên dành riêng của SQLAlchemy**: nếu đặt attr là `metadata` sẽ hỏng mapper — Task 2 test alias `chunk_metadata`.
- **Provider embedding thiếu key**: phải báo lỗi rõ ràng thay vì gọi API với key rỗng — Task 3 test `test_shopaikey_requires_api_key`.
- **Test để lại dữ liệu rác / vi phạm FK RESTRICT của `users`**: cleanup phải xoá `knowledge_documents` trước `users` — Task 4 dùng `try/finally`.
- **Provider trả sai số chiều** (tham số `dimensions` bị bỏ qua): Task 4 assert `len(vector) == 768` trên kết quả thật, không chỉ assert config.
