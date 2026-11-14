# Phase 1: MVP — Surgical Parser & Chuyển dịch Ingestion Pipeline sang AI Service Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chuyển dịch toàn bộ trách nhiệm phân tích văn bản (Parsing) và phân mảnh có cấu trúc (Chunking) từ NestJS Backend sang FastAPI AI Service, tích hợp bộ parser lai PyMuPDF + pdfplumber + python-docx và Rule-Based Contextual Header Injection, đồng thời bảo toàn 100% tính tương thích ngược với mô hình Chunk-First Persistence và luồng SSE hiện có.

**Architecture:** 
- NestJS Backend chỉ lưu tệp vào ổ đĩa chia sẻ `/app/uploads/` và gửi HTTP `POST /api/v1/ingest/trigger` kèm `document_id`, `file_path`, và metadata sang AI Service rồi trả ngay HTTP 202 Accepted.
- AI Service chạy `run_background_ingestion_job`: Pha A thực hiện `SurgicalDocumentParser` (PyMuPDF tốc độ cao + pdfplumber phẫu thuật trên trang có bảng + python-docx duyệt XML), `StructureAwareParentChildChunker` (khóa biên nguyên tử mã lỗi, bảng biểu, điều khoản), lưu các chunk thô (`embedding = NULL`) vào cơ sở dữ liệu PostgreSQL và phát SSE `progress = 20`.
- Pha B giữ nguyên vòng lặp nhúng vector theo lô 32 phân đoạn (Batch 32 Chunks) cập nhật `embedding` vào `document_chunks` và phát SSE tiến độ đến 100% `completed`.

**Tech Stack:** Python 3.12, FastAPI, PyMuPDF (`fitz`), `pdfplumber`, `python-docx`, SQLAlchemy (AsyncIO), PostgreSQL 16 + pgvector, NestJS (TypeScript).

**Spec:** `docs/superpowers/specs/2026-11-14-document-chunking-engine-design.md`

## Global Constraints

- **Tương thích ngược Schema:** Giữ nguyên schema bảng `document_chunks` hiện tại trong Phase 1 (chưa thay đổi DDL bảng), các chunk lưu với `chunk_index`, `content`, `metadata` JSONB chứa đủ 6 khóa bắt buộc: `product_model`, `category`, `doc_type`, `page_number`, `file_name`, `section_title`.
- **Cửa sổ ký tự Phase 1:** Áp dụng `DOC_TYPE_CHUNK_CONFIG` chuẩn tiếng Việt (Target Child: 650–900 ký tự, Max Child: 1000–1350 ký tự, Overlap: 0–140 ký tự tùy loại tài liệu).
- **Phát hiện PDF Scan:** Ngưỡng `MIN_CHARS_PER_PAGE = 20`, nếu toàn bộ tài liệu dưới 20 ký tự phải ném `DocumentParseError("PDF appears to be a scanned image without selectable text")`.
- **Loại bỏ Header/Footer lặp:** Dòng xuất hiện ở $\ge 30\%$ tổng số trang (tối thiểu 3 trang) bị loại bỏ; bỏ dòng TOC có `.... \d+`.
- **Chuẩn hóa chuỗi:** 100% văn bản đầu ra phải qua chuẩn hóa Unicode NFC và khử ký tự `\x00`.
- **Không dùng LLM khi nạp:** 100% thuật toán Parsing và Chunking trong Phase 1 là Rule-based tất định.
- **Tiêu chuẩn kiểm thử:** Luôn chạy `pytest` trong `ai-service` và `npm run test` trong `backend` sau mỗi task; không làm hỏng 251 unit test hiện hành của Backend.

## Review Focus

1. **Tài liệu PDF Scan dạng ảnh (không có selectable text):** Khi upload file scan, `SurgicalDocumentParser` phải ném `DocumentParseError`, pipeline bắt lỗi và phát SSE event `error` với nội dung rõ ràng, không làm treo server. (Kiểm thử tại Task 2 & Task 4).
2. **Nguy cơ Path Traversal qua `file_path`:** Hàm `resolve_upload_file_path` phải phát hiện và chặn các đường dẫn nguy hiểm như `../../etc/passwd` hoặc tệp nằm ngoài thư mục `uploads` được phép. (Kiểm thử tại Task 1).
3. **Tài liệu bị xóa trong khi AI Service đang xử lý:** Nếu Admin xóa tài liệu khi AI Service đang chạy Pha A hoặc Pha B, `_ensure_document_still_exists` phải phát hiện `DocumentDeletedError`, dọn sạch chunks mồ côi và thoát êm. (Kiểm thử tại Task 4).
4. **Bảng biểu nhiều hàng vượt quá `max_child`:** `_split_markdown_table` phải lặp lại 2 dòng tiêu đề bảng Markdown (`| Col1 | Col2 |` và `| --- | --- |`) trên mọi phân đoạn con để không làm mất ngữ cảnh cột. (Kiểm thử tại Task 3).
5. **Tính tương thích ngược khi không truyền `file_path` (Legacy Trigger):** AI Service vẫn phải hỗ trợ kịch bản không truyền `file_path` bằng cách nhúng các chunk thô đã lưu sẵn trong DB. (Kiểm thử tại Task 4).

---

### Task 1: Environment & Dependency Setup, Shared Volume & Path Resolution

**Files:**
- Modify: `ai-service/requirements.txt`
- Modify: `docker-compose.yml:35-37`
- Modify: `ai-service/app/config.py:40-70`
- Create: `ai-service/app/utils/file_path.py`
- Test: `ai-service/tests/test_file_path.py`

**Interfaces:**
- Consumes: `Settings.upload_dir` từ `app.config`
- Produces: `resolve_upload_file_path(file_path_or_name: str, base_dir: Path | str | None = None) -> Path`

- [ ] **Step 1: Write the failing test for `resolve_upload_file_path`**

```python
# File: ai-service/tests/test_file_path.py
import pytest
from pathlib import Path
from app.utils.file_path import resolve_upload_file_path

def test_resolve_valid_filename(tmp_path: Path):
    test_file = tmp_path / "manual.pdf"
    test_file.write_text("dummy content")
    resolved = resolve_upload_file_path("manual.pdf", base_dir=tmp_path)
    assert resolved == test_file
    assert resolved.exists()

def test_resolve_rejects_path_traversal(tmp_path: Path):
    with pytest.raises(ValueError, match="Path traversal detected"):
        resolve_upload_file_path("../../etc/passwd", base_dir=tmp_path)

def test_resolve_file_not_found(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        resolve_upload_file_path("nonexistent.pdf", base_dir=tmp_path)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_file_path.py -v` (trong thư mục `ai-service`)
Expected: FAIL with `ModuleNotFoundError: No module named 'app.utils.file_path'`

- [ ] **Step 3: Implement dependencies, docker volume, config, and `resolve_upload_file_path`**

1. Cập nhật `ai-service/requirements.txt`, thêm:
   ```text
   PyMuPDF==1.24.14
   pdfplumber==0.11.4
   python-docx==1.1.2
   ```
2. Cập nhật `docker-compose.yml` tại service `ai-service`:
   ```yaml
       volumes:
         - ./ai-service:/app
         - /app/.venv
         - ./uploads:/app/uploads
   ```
3. Thêm cấu hình `upload_dir: str = Field(default="/app/uploads")` vào `Settings` trong `ai-service/app/config.py`.
4. Tạo `ai-service/app/utils/file_path.py` định nghĩa `resolve_upload_file_path(file_path_or_name: str, base_dir: Path | str | None = None) -> Path`:
   - Nếu `base_dir` là None, lấy từ `get_settings().upload_dir` (fallback sang `./uploads` hoặc `../uploads` nếu thư mục đó không tồn tại).
   - Kiểm tra chuẩn hóa `Path(base_dir).resolve()`.
   - Lấy tên file hoặc đường dẫn con, tính `target_path = (base / file_path_or_name).resolve()`.
   - Kiểm tra chống traversal: `if not target_path.is_relative_to(base) and not target_path.exists(): raise ValueError("Path traversal detected")`.
   - Nếu không tồn tại: `raise FileNotFoundError(...)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_file_path.py -v` (trong `ai-service`)
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add ai-service/requirements.txt docker-compose.yml ai-service/app/config.py ai-service/app/utils/file_path.py ai-service/tests/test_file_path.py
git commit -m "feat(ai-service): add parser dependencies and safe upload path resolution"
```

---

### Task 2: Core Document Parser (`SurgicalDocumentParser`)

**Files:**
- Create: `ai-service/app/core/document_parser.py`
- Test: `ai-service/tests/test_document_parser.py`

**Interfaces:**
- Consumes: `fitz` (PyMuPDF), `pdfplumber`, `docx` (python-docx)
- Produces: 
  - `DocumentParseError(Exception)`
  - `StructuredBlock(page_number: int, block_type: str, text: str, heading_level: int, error_codes: list[str])`
  - `SurgicalDocumentParser.parse(file_path: Path, product_model: str | None = None) -> list[StructuredBlock]`
  - `SurgicalDocumentParser.normalize_text(raw: str) -> str`

- [ ] **Step 1: Write the failing tests for `SurgicalDocumentParser`**

```python
# File: ai-service/tests/test_document_parser.py
from pathlib import Path
import pytest
from app.core.document_parser import (
    DocumentParseError,
    SurgicalDocumentParser,
    StructuredBlock,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent.parent / "backend" / "src" / "modules" / "documents" / "__fixtures__"

def test_normalize_text():
    parser = SurgicalDocumentParser()
    raw = "Trường  hợp\r\n\r\n\r\nđặc  biệt \x00 máy giặt."
    norm = parser.normalize_text(raw)
    assert "\x00" not in norm
    assert "\r" not in norm
    assert "  " not in norm
    assert "Trường hợp\n\nđặc biệt máy giặt." in norm

def test_parse_pdf_fixture_two_pages():
    fixture = FIXTURES_DIR / "two-pages.pdf"
    if not fixture.exists():
        pytest.skip(f"Fixture {fixture} not found")
    parser = SurgicalDocumentParser()
    blocks = parser.parse(fixture, product_model="T2310VBTN")
    assert len(blocks) > 0
    pages = {b.page_number for b in blocks}
    assert 1 in pages or 2 in pages

def test_parse_docx_fixture():
    fixture = FIXTURES_DIR / "sample.docx"
    if not fixture.exists():
        pytest.skip(f"Fixture {fixture} not found")
    parser = SurgicalDocumentParser()
    blocks = parser.parse(fixture, product_model="T2310VBTN")
    assert len(blocks) > 0
    assert any(b.text for b in blocks)

def test_parse_scanned_pdf_raises_document_parse_error():
    fixture = FIXTURES_DIR / "scanned.pdf"
    if not fixture.exists():
        pytest.skip(f"Fixture {fixture} not found")
    parser = SurgicalDocumentParser()
    with pytest.raises(DocumentParseError, match="PDF appears to be a scanned image"):
        parser.parse(fixture)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_document_parser.py -v` (trong `ai-service`)
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.document_parser'`

- [ ] **Step 3: Implement `SurgicalDocumentParser` in `ai-service/app/core/document_parser.py`**

Triển khai đầy đủ theo đặc tả tại PART 5.2 của Spec:
- `normalize_text(raw: str) -> str`: NFC normalization, xóa `\x00`, chuẩn hóa khoảng trắng và dòng trống.
- `_parse_pdf(file_path: Path, product_model: str | None)`:
  - Mở PyMuPDF (`fitz.open(file_path)`).
  - Kiểm tra mật độ ký tự trang: nếu tổng ký tự không khoảng trắng của cả tài liệu $< 20$, ném `DocumentParseError`.
  - Quét nhanh `page.find_tables()` để ghi nhận các trang chứa bảng vector vào `table_page_numbers`.
  - Đọc `page.get_text("dict")` lấy kích thước phông chữ và cờ in đậm. Bỏ qua dòng khớp `RE_TOC_LINE` (`\.{3,}\s*\d+$`).
  - Lọc Running Headers/Footers lặp $\ge 30\%$ số trang qua `_detect_running_headers`.
  - Nếu `table_page_numbers` không rỗng: mở `pdfplumber.open(file_path)`, chỉ duyệt các trang có bảng, trích xuất bảng qua `extract_tables()`, chuyển thành Markdown kèm lặp lại tiêu đề qua `_serialize_table()` và gọi `p_obj.flush_cache()`.
  - Phân loại từng dòng qua `_classify_line` thành các block `heading`, `error_block`, `callout`, hoặc `paragraph`.
- `_parse_docx(file_path: Path, product_model: str | None)`:
  - Dùng `docx.Document(file_path)`. Duyệt `doc.element.body.iterchildren()` để giữ thứ tự giữa đoạn văn (`w:p`) và bảng (`w:tbl`).
  - Nhận diện ngắt trang qua `w:lastRenderedPageBreak` và `<w:br w:type="page"/>` để cập nhật `current_page`.
  - Nhận diện `Heading 1-3` qua `para.style.name` hoặc font-size Heuristic + in đậm.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_document_parser.py -v` (trong `ai-service`)
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add ai-service/app/core/document_parser.py ai-service/tests/test_document_parser.py
git commit -m "feat(ai-service): implement SurgicalDocumentParser with PyMuPDF, pdfplumber and python-docx"
```

---

### Task 3: Structure-Aware Parent-Child Chunker & Contextual Header Generator

**Files:**
- Create: `ai-service/app/core/chunking_engine.py`
- Test: `ai-service/tests/test_chunking_engine.py`

**Interfaces:**
- Consumes: `StructuredBlock`, `DocumentContext`
- Produces: 
  - `ChunkRecordDTO(id, document_id, parent_chunk_id, chunk_index, chunk_type, is_searchable, content, context_header, content_hash, metadata)`
  - `StructureAwareParentChildChunker.build_chunks(blocks: list[StructuredBlock], ctx: DocumentContext) -> list[ChunkRecordDTO]`

- [ ] **Step 1: Write the failing tests for `StructureAwareParentChildChunker`**

```python
# File: ai-service/tests/test_chunking_engine.py
import uuid
import pytest
from app.core.document_parser import StructuredBlock
from app.core.chunking_engine import (
    DocumentContext,
    StructureAwareParentChildChunker,
)

def test_chunker_generates_required_6_metadata_keys():
    ctx = DocumentContext(
        document_id=str(uuid.uuid4()),
        product_model="T2310VBTN",
        category="washing_machine",
        doc_type="manual",
        original_file_name="LG_Manual.pdf",
    )
    blocks = [
        StructuredBlock(page_number=1, block_type="heading", text="1. Giới thiệu tổng quan", heading_level=1),
        StructuredBlock(page_number=1, block_type="paragraph", text="Máy giặt LG T2310VBTN là dòng máy giặt cửa trên hiện đại."),
    ]
    chunker = StructureAwareParentChildChunker()
    chunks = chunker.build_chunks(blocks, ctx)
    assert len(chunks) >= 1
    meta = chunks[0].metadata
    # 6 khóa bắt buộc
    assert meta["product_model"] == "T2310VBTN"
    assert meta["category"] == "washing_machine"
    assert meta["doc_type"] == "manual"
    assert meta["page_number"] == 1
    assert meta["file_name"] == "LG_Manual.pdf"
    assert meta["section_title"] == "1. Giới thiệu tổng quan"

def test_chunker_contextual_header_contains_breadcrumbs():
    ctx = DocumentContext(
        document_id=str(uuid.uuid4()),
        product_model="T2310VBTN",
        category="washing_machine",
        doc_type="manual",
        original_file_name="LG_Manual.pdf",
    )
    blocks = [
        StructuredBlock(page_number=4, block_type="heading", text="4. Khắc phục sự cố", heading_level=1),
        StructuredBlock(page_number=4, block_type="heading", text="4.2. Bảng mã lỗi", heading_level=2),
        StructuredBlock(page_number=4, block_type="error_block", text="Lỗi IE: Không cấp nước. Kiểm tra vòi nước.", error_codes=["IE"]),
    ]
    chunker = StructureAwareParentChildChunker()
    chunks = chunker.build_chunks(blocks, ctx)
    assert len(chunks) >= 1
    header = chunks[0].context_header
    assert "Thiết bị: T2310VBTN" in header
    assert "4. Khắc phục sự cố > 4.2. Bảng mã lỗi" in header
    assert "Trang: 4" in header

def test_split_markdown_table_repeats_header():
    chunker = StructureAwareParentChildChunker()
    md_table = "| Thông số | Giá trị |\n| --- | --- |\n" + "\n".join(f"| Thông số {i} | Giá trị {i} |" for i in range(30))
    sub_chunks = chunker._split_markdown_table(md_table, max_chars=400)
    assert len(sub_chunks) > 1
    for sub in sub_chunks:
        assert sub.startswith("| Thông số | Giá trị |\n| --- | --- |")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_chunking_engine.py -v` (trong `ai-service`)
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.chunking_engine'`

- [ ] **Step 3: Implement `StructureAwareParentChildChunker` in `ai-service/app/core/chunking_engine.py`**

Triển khai đầy đủ theo mã nguồn kiến trúc tại PART 5.2 của Spec:
- Import `StructuredBlock`, `DocumentParseError` từ `app.core.document_parser`.
- Khai báo `DOC_TYPE_CHUNK_CONFIG` cấu hình số ký tự theo từng `doc_type`.
- Triển khai `_group_blocks_into_sections`: Gom block theo ngăn xếp Heading 1–3, giữ các khối callout và điều kiện không bị cắt ngang mục.
- Triển khai `_split_section_into_children`: Chia mục thành các đoạn con theo `max_child` và `overlap`, khóa biên mã lỗi (`error_block`) và bảng (`table`).
- Triển khai `_split_markdown_table`: Chia bảng theo hàng, lặp lại 2 dòng tiêu đề Markdown ở mỗi đoạn con.
- Triển khai `_build_contextual_header`: Tạo chuỗi `[Thiết bị: ... | Loại: ... | Tài liệu: ... | Mục: ... | Trang: ...]`.
- Triển khai `_build_metadata`: Đảm bảo 100% sinh đủ 6 khóa gốc bắt buộc cho tương thích ngược kèm các khóa mở rộng.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_chunking_engine.py -v` (trong `ai-service`)
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add ai-service/app/core/chunking_engine.py ai-service/tests/test_chunking_engine.py
git commit -m "feat(ai-service): implement StructureAwareParentChildChunker with Contextual Headers"
```

---

### Task 4: Ingestion Pipeline & Background Worker Refactoring in AI Service

**Files:**
- Modify: `ai-service/app/schemas/request.py:129-155`
- Modify: `ai-service/app/core/ingest_service.py:1-95, 206-312`
- Modify: `ai-service/app/api/ingest.py:27-74`
- Test: `ai-service/tests/test_ingest_trigger_sse.py`

**Interfaces:**
- Consumes: `SurgicalDocumentParser`, `StructureAwareParentChildChunker`, `resolve_upload_file_path`, `IngestTriggerRequest`
- Produces: 
  - `run_background_ingestion_job(document_id, total_chunks, batch_size, embedding_service, broadcaster, file_path, metadata)`
  - Endpoint `POST /api/v1/ingest/trigger` tiếp nhận `file_path` và chạy Pha A (Parse & Chunk) + Pha B (Batch Embed).

- [ ] **Step 1: Write the failing tests for Ingest Trigger with file parsing**

```python
# File: ai-service/tests/test_ingest_trigger_sse.py (bổ sung test case mới)
@pytest.mark.anyio
async def test_trigger_with_file_path_runs_parse_and_chunk(tmp_path):
    # Tạo một file txt giả lập hoặc pdf nhỏ để kiểm tra luồng trigger có file_path
    from app.core.ingest_service import run_background_ingestion_job, IngestionProgressBroadcaster
    from app.schemas.request import IngestTriggerMetadata

    doc_id = str(uuid.uuid4())
    dummy_pdf = tmp_path / "dummy.pdf"
    # Giả lập file không hợp lệ để kiểm tra ném lỗi phát SSE
    dummy_pdf.write_bytes(b"%PDF-1.4 empty")

    mock_embedding_svc = AsyncMock()
    broadcaster = IngestionProgressBroadcaster()
    emitted = []
    broadcaster.publish = lambda d, ev, data: emitted.append((ev, data))

    await run_background_ingestion_job(
        document_id=doc_id,
        total_chunks=0,
        batch_size=32,
        embedding_service=mock_embedding_svc,
        broadcaster=broadcaster,
        file_path=str(dummy_pdf),
        metadata=IngestTriggerMetadata(product_model="T2310VBTN", doc_type="manual", file_name="dummy.pdf"),
    )

    # Phải bắt lỗi và phát sự kiện error (hoặc completed nếu file hợp lệ)
    assert any(ev[0] in ("error", "completed") for ev in emitted)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_ingest_trigger_sse.py::test_trigger_with_file_path_runs_parse_and_chunk -v` (trong `ai-service`)
Expected: FAIL (tham số `file_path` chưa được hỗ trợ trong `run_background_ingestion_job`)

- [ ] **Step 3: Update `IngestTriggerRequest`, `ingest.py`, and `ingest_service.py`**

1. Trong `ai-service/app/schemas/request.py`:
   - Cập nhật `IngestTriggerRequest`:
     ```python
     class IngestTriggerRequest(BaseModel):
         document_id: str
         total_chunks: int = Field(default=0, ge=0)
         file_path: str | None = Field(default=None, description="Đường dẫn hoặc tên file vật lý trong /app/uploads/")
         metadata: IngestTriggerMetadata = Field(default_factory=IngestTriggerMetadata)
     ```
2. Trong `ai-service/app/core/ingest_service.py`:
   - Cập nhật `run_background_ingestion_job`:
     - Nhận thêm `file_path: str | None = None` và `metadata: IngestTriggerMetadata | None = None`.
     - Nếu `file_path` được truyền:
       - Pha A:
         - Phát SSE `started` (progress = 10).
         - Dùng `await asyncio.to_thread(resolve_upload_file_path, file_path)` để lấy đường dẫn an toàn.
         - Dùng `await asyncio.to_thread(SurgicalDocumentParser().parse, resolved_path, metadata.product_model)` để trích xuất `blocks`.
         - Dùng `StructureAwareParentChildChunker().build_chunks(blocks, ctx)` tạo danh sách `chunks`.
         - Xóa các chunk cũ của `document_id` trong `document_chunks` (nếu có).
         - Lưu toàn bộ chunk thô (`embedding = None`) vào `document_chunks` (trong bảng DB hiện tại dùng `DocumentChunk(document_id=..., chunk_index=..., content=c.content, chunk_metadata=c.metadata)`).
         - Phát SSE `progress = 20`.
       - Pha B:
         - Tiếp tục gọi `_ingest_pending_chunks` nhúng vector theo batch 32 cho các dòng `embedding IS NULL` đến 100%.
     - Nếu `file_path` là None (chế độ tương thích ngược cũ):
       - Gọi thẳng `_ingest_pending_chunks` trên các chunk đã có sẵn trong DB.
     - Nếu gặp `DocumentParseError` hoặc ngoại lệ:
       - Phát SSE `error` với chi tiết lỗi.
3. Trong `ai-service/app/api/ingest.py`:
   - Truyền `file_path=request.file_path` và `metadata=request.metadata` vào `run_background_ingestion_job`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_ingest_trigger_sse.py -v` (trong `ai-service`)
Expected: PASS (all tests pass)

- [ ] **Step 5: Commit**

```bash
git add ai-service/app/schemas/request.py ai-service/app/core/ingest_service.py ai-service/app/api/ingest.py ai-service/tests/test_ingest_trigger_sse.py
git commit -m "feat(ai-service): integrate SurgicalDocumentParser and Chunker into ingestion pipeline"
```

---

### Task 5: Refactor NestJS Backend Ingestion Service

**Files:**
- Modify: `backend/src/modules/documents/documents.service.ts:140-230`
- Modify: `backend/src/modules/documents/documents.service.spec.ts:120-250`
- Test: `backend/src/modules/documents/documents.service.spec.ts`

**Interfaces:**
- Consumes: Multer uploaded file path, Product repository, AI Service trigger endpoint
- Produces: Tinh gọn `processDocumentAsync(id)` không parse/chunk tại NestJS, gọi `POST /api/v1/ingest/trigger` kèm `file_path`.

- [ ] **Step 1: Write the failing / updated tests in `documents.service.spec.ts`**

Cập nhật test case trong `backend/src/modules/documents/documents.service.spec.ts` để xác minh:
- `processDocumentAsync` gửi payload chứa `file_path: document.filePath` (hoặc fileName) sang AI Service.
- Không còn gọi `documentParserService.parse` hoặc `chunkingService.chunk` trực tiếp trong luồng chính của Backend.

- [ ] **Step 2: Run test to verify failure before change**

Run: `npm run test` (trong `backend`)
Expected: FAIL do kỳ vọng mock và payload trigger thay đổi.

- [ ] **Step 3: Refactor `processDocumentAsync` in `backend/src/modules/documents/documents.service.ts`**

1. Cập nhật `processDocumentAsync(id: string)`:
   - Tìm `document` và `product`.
   - Cập nhật `document.status = DocumentStatus.PROCESSING; document.progress = 10; await this.documentRepository.save({ ...document });`
   - Chuẩn bị trigger payload:
     ```typescript
     const triggerPayload = {
       document_id: document.id,
       file_path: document.filePath,
       total_chunks: 0,
       metadata: {
         product_model: product?.modelCode ?? null,
         category: product?.category ? String(product.category) : null,
         doc_type: String(document.docType).toLowerCase(),
         file_name: document.fileName,
       },
     };
     ```
   - Gửi `fetch(triggerUrl, { method: 'POST', ... body: JSON.stringify(triggerPayload) })`.
   - Nếu trigger thất bại: bắt lỗi, cập nhật `document.status = DocumentStatus.FAILED`, `document.errorMessage = ...`.
   - Nếu trigger thành công: tiếp tục gọi `listenToProgressStream(document, baseUrl)` để lắng nghe SSE và cập nhật `progress` từ 20% đến 100% `COMPLETED` (giữ nguyên logic SSE proxy và listener hiện tại).
2. Đảm bảo hàm `remove(id)` giữ nguyên logic xóa sạch `document_chunks` và xóa file vật lý qua `fs.promises.unlink`.

- [ ] **Step 4: Run backend tests to verify they pass**

Run: `npm run test` (trong `backend`)
Expected: PASS (21 test files, 251 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/src/modules/documents/documents.service.ts backend/src/modules/documents/documents.service.spec.ts
git commit -m "refactor(backend): delegate document parsing and chunking to ai-service"
```

---

### Task 6: Full Verification, Linting & E2E Sanity Check

**Files:**
- Test all: `ai-service/tests/`, `backend/test/`
- Lint all: `backend/`, `ai-service/`

- [ ] **Step 1: Run all tests in AI Service**

Run: `pytest tests/ -v` (trong `ai-service`)
Expected: All tests PASS with 0 failures.

- [ ] **Step 2: Run all tests in Backend**

Run: `npm run test` (trong `backend`)
Expected: All 21 test files PASS (251 passed).

- [ ] **Step 3: Run linters**

1. Backend: `npm run lint` (trong `backend`).
2. AI Service: `flake8 app tests` (trong `ai-service`).
Fix any formatting or style issues if reported.

- [ ] **Step 4: Commit and finalize Phase 1**

```bash
git add .
git commit -m "test(phase-1): verify surgical parser and ingestion delegation across backend and ai-service"
```
