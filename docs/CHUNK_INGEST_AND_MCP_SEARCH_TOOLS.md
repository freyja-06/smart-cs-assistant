# Kiến Trúc Chi Tiết: Chunking, Ingesting & 3 MCP Search Tools

> **Hệ thống:** Smart CS Assistant  
> **Cập nhật:** 14/11/2026  
> **Phạm vi:** Luồng xử lý tài liệu từ tiếp nhận (Upload) -> Bóc tách & Cắt đoạn (Chunking) -> Lưu trữ thô (Chunk-First) -> Nhúng vector theo lô (Batch Ingesting & SSE) -> Tra cứu thông minh qua 3 MCP Search Tools (Hybrid Search RRF).

---

## 1. Tổng Quan Kiến Trúc (End-to-End Pipeline)

Hệ thống tuân thủ nghiêm ngặt nguyên tắc **Chunk-First Asynchronous Ingestion**:
- **Backend (NestJS):** Đảm nhiệm việc tiếp nhận file, chuẩn hóa văn bản, bóc tách cấu trúc theo trang & mục, và lưu toàn bộ chunks thô (`embedding = NULL`) vào cơ sở dữ liệu trước khi kích hoạt AI Service.
- **AI Service (FastAPI):** Đảm nhiệm việc nhúng vector theo lô (Batch Embedding 32 chunks) qua Ollama hoặc Google Gemini (768 chiều), cập nhật vector vào PostgreSQL (`pgvector`), và phát sự kiện tiến trình qua Server-Sent Events (SSE).
- **PostgreSQL 16 + pgvector:** Bảng duy nhất `document_chunks` kết hợp chỉ mục vector HNSW và Full-Text Search (tsvector GIN) phục vụ Hybrid Search.
- **MCP Tools Layer:** 3 công cụ chuyên biệt sử dụng Reciprocal Rank Fusion (RRF) để cung cấp ngữ cảnh chính xác cao nhất cho LLM Agent.

```
[User / Admin]
       │ (1) POST /api/v1/documents/upload (PDF / DOCX)
       ▼
┌────────────────────────────────────────────────────────┐
│                   BACKEND (NestJS)                     │
│  - DocumentParserService: Trích xuất text theo trang   │
│  - ChunkingService: Loại header lặp, nhận diện mục     │
│  - Lưu DB: knowledge_documents (status: pending, 20%)   │
│  - Lưu DB: document_chunks (embedding = NULL)           │
│  - (2) POST /api/v1/ingest/trigger ──────────────────┐  │
│  - (5) Lắng nghe SSE stream & cập nhật DB (20% -> 100%)│
└──────────────────────────────────────────────────────│─┘
                                                       │
                                                       ▼
┌────────────────────────────────────────────────────────┐
│                 AI SERVICE (FastAPI)                   │
│  - (3) Nhận trigger, spawn Background Task            │
│  - (4) Query chunk thô (embedding IS NULL)            │
│  - Nhúng vector theo lô (Batch 32 chunks, 768d)       │
│  - Update embedding vào document_chunks               │
│  - Phát SSE: started (20%) -> progress -> completed    │
└────────────────────────────────────────────────────────┘
                               │
                               ▼
┌────────────────────────────────────────────────────────┐
│            POSTGRESQL (pgvector + GIN)                 │
│  - knowledge_documents (metadata tài liệu)             │
│  - document_chunks (content, metadata jsonb, vector)   │
│  - Chỉ mục HNSW (vector_cosine_ops, m=16, ef=64)       │
│  - Chỉ mục GIN (fts tsvector)                          │
└────────────────────────────────────────────────────────┘
                               ▲
                               │ RRF Hybrid Search
┌──────────────────────────────┴─────────────────────────┐
│                 3 MCP SEARCH TOOLS                     │
│  1. search_user_manuals (Tìm hướng dẫn vận hành)       │
│  2. lookup_error_code (Tra mã lỗi, nguyên nhân, bước xử lý) │
│  3. check_warranty_policy (Tra cứu chính sách bảo hành)│
└────────────────────────────────────────────────────────┘
```

---

## 2. Luồng Chi Tiết: Chunking & Ingesting

### 2.1. Tiếp nhận tài liệu & Phân tích cấu trúc (Document Parsing)
- **File tiếp nhận:** Hỗ trợ PDF (dùng `pdf-parse`) và Word/DOCX (dùng `mammoth`).
- **Phân tách theo trang (`DocumentParserService`):**
  - Giữ lại số trang thực tế (`pageNumber >= 1`).
  - Chuẩn hóa ký tự khoảng trắng, xuống dòng, loại bỏ các ký tự điều khiển rác.

### 2.2. Chiến lược cắt đoạn thông minh (`ChunkingService`)
File cài đặt: `backend/src/modules/documents/chunking.service.ts`

1. **Loại bỏ Header/Footer chạy lặp (Running Headers/Footers):**
   - Thuật toán thống kê tần suất: những dòng xuất hiện ở $\ge 30\%$ tổng số trang (tối thiểu 3 trang) được nhận diện là header/footer chạy dọc tài liệu và bị loại bỏ để tránh làm loãng ngữ nghĩa.
   - Loại bỏ số trang đơn độc hoặc đánh số lặp theo trang (`pageNumber ± 1`).
   - Loại trừ các từ cảnh báo ngắn (callouts như *cảnh báo, lưu ý, note, warning*) khỏi danh sách header lặp.

2. **Nhận diện tiêu đề mục (Section Heading Detection):**
   - Sử dụng từ khóa nghiệp vụ chuyên môn (`SECTION_KEYWORDS`):
     - *Thông số kỹ thuật / specifications*
     - *Hướng dẫn lắp đặt / installation*
     - *Hướng dẫn sử dụng / vận hành / operation*
     - *Bảng mã lỗi / troubleshooting / error codes*
     - *Cảnh báo an toàn / safety warnings*
     - *Điều khoản bảo hành / warranty policy*
     - *Bảo trì / vệ sinh / maintenance*
   - Kết hợp biểu thức chính quy nhận diện tiền tố cấu trúc văn bản (`PREFIX_REGEX`):
     - Cấu trúc: `Phần 1`, `Chương II`, `Mục 3.1`, `Section A`, `1.2.3`, `IV.`, `A.`
   - Khi phát hiện tiêu đề mới, nội dung kế tiếp sẽ gắn liền với `section_title` đó (mặc định ban đầu là `"General"`).

3. **Kích thước đoạn cắt (Chunk Sizing & Overlap):**
   - **Kích thước tối đa:** `MAX_CHUNK_CHARS = 1200` ký tự (tương đương khoảng 250 - 300 tokens tiếng Việt).
   - **Độ chồng lặp:** `CHUNK_OVERLAP = 150` ký tự.
   - Điểm cắt ưu tiên tại ranh giới đoạn văn (`\n\n`), câu văn (`. `, `! `, `? `), hoặc dấu phẩy để không làm đứt gãy ý nghĩa câu.

4. **6 Trường Metadata bắt buộc trong mỗi Chunk:**
   Mỗi chunk lưu trong cột `metadata` (JSONB) gồm đủ 6 trường:
   ```json
   {
     "product_model": "T2310VBTN",
     "category": "washing_machine",
     "doc_type": "manual",
     "page_number": 12,
     "file_name": "Manual_T2310VBTN.pdf",
     "section_title": "Hướng dẫn bảo dưỡng & Vệ sinh định kỳ"
   }
   ```

### 2.3. Lưu trữ thô & Chuyển giao bất đồng bộ (Chunk-First)
1. **Lưu DB:**
   - Tạo bản ghi `knowledge_documents` với `status = 'pending'`, `progress = 0`.
   - Lưu toàn bộ các chunk đã cắt vào `document_chunks` theo lô 50 bản ghi với `embedding = NULL`.
   - Cập nhật `knowledge_documents.progress = 20`.
2. **Kích hoạt AI Service (`POST /api/v1/ingest/trigger`):**
   - Payload gửi sang AI Service:
     ```json
     {
       "document_id": "fd23232b-70aa-4132-adcf-94578e980ea5",
       "total_chunks": 45,
       "metadata": {
         "product_model": "T2310VBTN",
         "category": "washing_machine",
         "doc_type": "manual",
         "file_name": "Manual_T2310VBTN.pdf"
       }
     }
     ```
   - AI Service trả về `202 Accepted` ngay lập tức và khởi chạy Background Task (`asyncio.create_task`).
   - Backend chuyển sang mở kết nối SSE tới `GET /api/v1/ingest/events/:document_id` của AI Service.

### 2.4. Xử lý Vectorization & Đồng bộ SSE (AI Service)
File cài đặt: `ai-service/app/core/ingest_service.py` & `ai-service/app/api/ingest.py`

1. **Truy vấn chunks chưa nhúng:**
   - Lọc các bản ghi theo `document_id` có `embedding IS NULL`, sắp xếp tăng dần theo `chunk_index`.
2. **Batch Embedding:**
   - Kích thước lô: `DEFAULT_INGEST_BATCH_SIZE = 32`.
   - Sử dụng Factory Pattern (`BaseEmbeddingService`):
     - `GoogleEmbeddingService`: Gọi `text-embedding-004` (768 chiều).
     - `OllamaEmbeddingService`: Gọi model local (mặc định `nomic-embed-text` / `bge-m3`, định hình cố định 768 chiều).
   - Kiểm tra chặt chẽ tính hợp lệ: đủ số lượng vector trong batch, không chứa giá trị `NaN` hoặc `Inf`, đúng kích thước `vector(768)`.
3. **Cập nhật & Chỉ mục hóa:**
   - Ghi đè vector vào cột `embedding` và `db.commit()`.
   - Trigger PostgreSQL `trg_document_chunks_fts` tự động đồng bộ trường `fts` (`tsvector`) phục vụ tìm kiếm từ khóa.
4. **Phát sự kiện tiến độ qua SSE:**
   - **`started`:** Khởi tạo tiến trình (`progress = 20`).
   - **`progress`:** Tính toán công thức:
     $$\text{progress} = 20 + \left\lfloor 80 \times \frac{\text{processed\_chunks}}{\text{total\_chunks}} \right\rfloor$$
     (Giới hạn tối đa 99% cho đến khi toàn bộ hoàn tất).
   - **`completed`:** Hoàn tất toàn bộ chunks (`progress = 100`, `status = 'completed'`).
   - **`error`:** Khi có sự cố, phát lỗi, ghi nhận `status = 'failed'` và rollback an toàn.
5. **Cơ chế Xóa Sạch (Safe Delete & Cascade):**
   - Khóa ngoại ở cấp PostgreSQL: `FOREIGN KEY (document_id) REFERENCES knowledge_documents(id) ON DELETE CASCADE`.
   - Khi xóa tài liệu ở Backend (`DELETE /api/v1/documents/:id`), toàn bộ chunks vector trong `document_chunks` bị xóa sạch tức thì ở cấp CSDL, tránh 100% chunk vector mồ côi làm nhiễu kết quả RAG.

---

## 3. Cốt Lõi Tìm Kiếm: Hybrid Search RRF

Cả 3 công cụ MCP bên dưới đều sử dụng hàm lõi `execute_hybrid_rrf_search` (`ai-service/app/core/hybrid_search.py`).

### 3.1. Thuật toán Reciprocal Rank Fusion (RRF)
RRF kết hợp xếp hạng từ 2 nhánh độc lập:
1. **Nhánh Vector (Dense Retrieval):** Tính khoảng cách Cosine trên pgvector (`embedding <=> :query_vec`). Đánh giá sự tương đồng ngữ nghĩa.
2. **Nhánh Full-Text Search (Sparse Retrieval):** Đánh giá mức độ khớp từ khóa qua `ts_rank_cd(fts_vec, plainto_tsquery('simple', :query))` và cộng thưởng điểm nếu khớp chính xác từ khóa định danh (`exact_keyword`).

Điểm số tổng hợp được tính theo công thức:
$$RRF\_Score = \frac{W_{vec}}{k + Rank_{vec}} + \frac{W_{fts}}{k + Rank_{fts}}$$
Trong đó:
- $k = 60$ (hằng số tiêu chuẩn RRF).
- $W_{vec}, W_{fts}$ là trọng số tương ứng cho từng ngữ cảnh nghiệp vụ.

---

## 4. Ba (3) MCP Search Tools Chi Tiết

### 4.1. Tool 1: `search_user_manuals`
- **Mục đích:** Tra cứu quy trình sử dụng, các bước thao tác, hướng dẫn lắp đặt, thông số kỹ thuật và cảnh báo an toàn từ sách hướng dẫn sử dụng.
- **File nguồn:** `ai-service/app/mcp/tools/search_user_manuals.py`
- **Bộ lọc:**
  - `doc_type = 'manual'`
  - `product_model`: Lọc chính xác theo model thiết bị của khách hàng.
- **Trọng số RRF:** `vector_weight = 1.0`, `fts_weight = 0.7` (Ưu tiên ngữ nghĩa tự nhiên).
- **Tham số đầu vào (`SearchUserManualsInput`):**
  | Trường | Kiểu dữ liệu | Bắt buộc | Mô tả |
  | :--- | :--- | :---: | :--- |
  | `query` | `str` | Có | Câu hỏi hoặc từ khóa thao tác (ví dụ: *"cách vệ sinh lưới lọc máy giặt"*) |
  | `product_model` | `str \| None` | Không | Mã model sản phẩm (ví dụ: `T2310VBTN`) |
  | `doc_type` | `Literal["manual"]` | Không | Mặc định `"manual"` |
  | `top_k` | `int` (1 - 20) | Không | Số lượng chunks kết quả (mặc định: 5) |
- **Kết quả trả về (`ManualSearchResult`):**
  - `content`: Đoạn trích dẫn hướng dẫn chi tiết.
  - `file_name`: Tên file gốc (ví dụ: `Manual_T2310VBTN.pdf`).
  - `page_number`: Số trang chính xác trong tài liệu gốc.
  - `section_title`: Tiêu đề mục chứa thông tin (ví dụ: *"Bảo dưỡng định kỳ"*).
  - `similarity_score`: Điểm tương đồng Cosine ($0.0 \to 1.0$).

---

### 4.2. Tool 2: `lookup_error_code`
- **Mục đích:** Tra cứu chuyên sâu về mã lỗi kỹ thuật hiển thị trên màn hình máy (LED, mã số), tìm ra nguyên nhân, các bước tự kiểm tra khắc phục tại nhà và cảnh báo an toàn điện/nước.
- **File nguồn:** `ai-service/app/mcp/tools/lookup_error_code.py`
- **Nguyên lý hoạt động đặc thù:**
  - Mã lỗi không lưu bảng riêng mà tra cứu trực tiếp trên `document_chunks`.
  - Chuẩn hóa mã lỗi thành chữ in hoa (ví dụ: `e10` $\to$ `E10`, `oe` $\to$ `OE`, `le` $\to$ `LE`).
  - **Tăng cường khớp chính xác (Exact Boost):** Truy vấn kết hợp `Mã lỗi <CODE> <symptom>`.
  - **Trọng số RRF:** `vector_weight = 1.0`, `fts_weight = 1.35` (Ưu tiên từ khóa mã lỗi cao hơn để tránh nhầm mã tương tự). Thưởng thêm `+1.5` điểm xếp hạng nếu nội dung chunk chứa chính xác chuỗi mã lỗi.
  - **Cấu trúc hóa đầu ra (`extract_structured_error_guidance`):** Tự động bóc tách thành 3 phần rõ ràng thay vì chỉ trả về một đoạn text thô.
- **Tham số đầu vào (`LookupErrorCodeInput`):**
  | Trường | Kiểu dữ liệu | Bắt buộc | Mô tả |
  | :--- | :--- | :---: | :--- |
  | `error_code` | `str` | Có | Mã lỗi trên màn hình thiết bị (ví dụ: `E10`, `IE`, `CL`) |
  | `product_model` | `str \| None` | Không | Model thiết bị đang gặp sự cố |
  | `symptom_description` | `str \| None` | Không | Hiện tượng thực tế kèm theo (ví dụ: *"máy không cấp nước"*) |
- **Kết quả trả về (`ErrorCodeLookupResult`):**
  - `cause`: Nguyên nhân gốc rễ gây ra mã lỗi.
  - `steps`: Danh sách các bước kiểm tra xử lý từng bước (step-by-step).
  - `safety_notes`: Các lưu ý an toàn bắt buộc (ngắt điện, khóa vòi nước).
  - `source`: Đối tượng gồm `file_name` và `page_number` chỉ rõ nguồn trích dẫn.

---

### 4.3. Tool 3: `check_warranty_policy`
- **Mục đích:** Tra cứu thời hạn bảo hành, điều kiện được bảo hành miễn phí, các trường hợp từ chối bảo hành và chính sách đổi trả sản phẩm.
- **File nguồn:** `ai-service/app/mcp/tools/check_warranty_policy.py`
- **Nguyên lý hoạt động đặc thù:**
  - `doc_type = 'warranty_policy'`
  - **Hỗ trợ chính sách chung (`include_general_docs = True`):** Tra cứu đồng thời chính sách dành riêng cho model sản phẩm và các chính sách bảo hành chung toàn hãng (`product_model IS NULL`).
  - **Trọng số RRF:** `vector_weight = 1.0`, `fts_weight = 0.8`.
- **Tham số đầu vào (`CheckWarrantyPolicyInput`):**
  | Trường | Kiểu dữ liệu | Bắt buộc | Mô tả |
  | :--- | :--- | :---: | :--- |
  | `product_model` | `str` | Có | Model thiết bị cần tra cứu bảo hành |
  | `query` | `str` | Có | Câu hỏi cụ thể (ví dụ: *"máy nén bảo hành bao lâu"*, *"chính sách đổi trả trong 7 ngày"*) |
- **Kết quả trả về (`list[WarrantyPolicyChunk]`):**
  - Danh sách các đoạn trích dẫn điều khoản chính sách.
  - Mỗi đoạn gồm `content`, `file_name`, `page_number`.

---

## 5. Bảng So Sánh 3 MCP Search Tools

| Đặc tính | `search_user_manuals` | `lookup_error_code` | `check_warranty_policy` |
| :--- | :--- | :--- | :--- |
| **Loại tài liệu (`doc_type`)** | `manual` | `manual`, `guide`, `faq` (toàn bộ) | `warranty_policy` |
| **Trọng số Vector / FTS** | `1.0 / 0.7` | `1.0 / 1.35` (Ưu tiên từ khóa) | `1.0 / 0.8` |
| **Khớp từ khóa chính xác** | Không bắt buộc | **Có** (Boost +1.5 khi khớp `exact_keyword`) | Khớp tự nhiên |
| **Bao gồm tài liệu chung** | Không (chỉ theo model) | Không (ưu tiên theo model) | **Có** (`include_general_docs = True`) |
| **Cấu trúc dữ liệu trả về** | Danh sách chunk kèm score | **Cấu trúc chuẩn**: nguyên nhân, các bước xử lý, cảnh báo an toàn, nguồn | Danh sách điều khoản kèm nguồn trích dẫn |
| **Mục đích sử dụng chính** | Hướng dẫn vận hành, vệ sinh, lắp đặt | Chẩn đoán & tự sửa chữa sự cố tại nhà | Giải đáp quyền lợi bảo hành, đổi trả |

---

## 6. Sơ Đồ Cơ Sở Dữ Liệu Tích Hợp (`document_chunks`)

Bảng `document_chunks` là kho lưu trữ chung phục vụ cả quá trình Ingesting và Search:

```sql
CREATE TABLE document_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID REFERENCES knowledge_documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL DEFAULT 0,
    content TEXT NOT NULL,
    embedding VECTOR(768),          -- NULL khi vừa upload, được AI Service nhúng sau
    fts TSVECTOR,                   -- Tự động sinh bởi trigger trg_document_chunks_fts
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb, -- 6 trường: product_model, category, doc_type, page_number, file_name, section_title
    created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT NOW()
);

-- Chỉ mục tối ưu hóa tốc độ tìm kiếm
CREATE INDEX idx_document_chunks_fts ON document_chunks USING gin(fts);
CREATE INDEX idx_document_chunks_metadata_gin ON document_chunks USING gin(metadata);
CREATE INDEX idx_document_chunks_embedding_hnsw ON document_chunks USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX idx_document_chunks_pending_embed ON document_chunks (document_id, chunk_index) WHERE embedding IS NULL;
```
