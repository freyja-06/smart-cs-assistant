-- File: docs/database/migrations/20261107_refactor_ingestion_fts_hnsw.sql
-- Mục đích:
-- 1. Cho phép document_chunks.embedding nhận NULL khi Backend lưu chunk thô.
-- 2. Bổ sung cột fts (tsvector) + Trigger tự động cập nhật phục vụ Keyword & Hybrid Search.
-- 3. Tạo GIN index cho fts, HNSW index cho vector(768) và Partial Index cho pending chunks.

BEGIN;

-- 1. Đảm bảo extension vector và uuid-ossp tồn tại
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. Cho phép cột embedding nhận giá trị NULL ở giai đoạn lưu thô
ALTER TABLE public.document_chunks
  ALTER COLUMN embedding DROP NOT NULL;

-- 3. Bổ sung cột Full-Text Search (tsvector)
ALTER TABLE public.document_chunks
  ADD COLUMN IF NOT EXISTS fts tsvector;

-- 4. Cập nhật fts cho toàn bộ dữ liệu hiện có trong bảng
UPDATE public.document_chunks
SET fts = to_tsvector('simple', coalesce(content, ''))
WHERE fts IS NULL;

-- 5. Tạo hàm và Trigger tự động sinh tsvector mỗi khi INSERT hoặc UPDATE content
-- Lý do dùng Trigger kết hợp 'simple' dictionary:
-- Tương thích 100% với cả TypeORM (khi synchronize: true) và SQLAlchemy mà không gặp lỗi
-- ghi đè vào GENERATED ALWAYS column khi ORM thực hiện INSERT/UPDATE.
CREATE OR REPLACE FUNCTION public.document_chunks_fts_trigger_fn()
RETURNS trigger AS $$
BEGIN
  NEW.fts := to_tsvector('simple', coalesce(NEW.content, ''));
  RETURN NEW;
END
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_document_chunks_fts ON public.document_chunks;

CREATE TRIGGER trg_document_chunks_fts
BEFORE INSERT OR UPDATE OF content
ON public.document_chunks
FOR EACH ROW
EXECUTE FUNCTION public.document_chunks_fts_trigger_fn();

-- 6. Tạo GIN Index cho Full-Text Search (Keyword Search)
CREATE INDEX IF NOT EXISTS idx_document_chunks_fts
  ON public.document_chunks USING gin (fts);

-- 7. Tạo GIN Index cho lọc Metadata JSONB (product_model, doc_type, category)
CREATE INDEX IF NOT EXISTS idx_document_chunks_metadata_gin
  ON public.document_chunks USING gin (metadata);

-- 8. Tạo HNSW Index cho tìm kiếm tương đồng Cosine trên pgvector(768)
-- Lưu ý: pgvector HNSW tự động bỏ qua các hàng có embedding IS NULL và chỉ đánh chỉ mục khi vector được UPDATE
CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding_hnsw
  ON public.document_chunks USING hnsw (embedding vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);

-- 9. Tạo Partial Index giúp AI Service truy vấn cực nhanh các chunks đang chờ nhúng của 1 tài liệu
CREATE INDEX IF NOT EXISTS idx_document_chunks_pending_embed
  ON public.document_chunks (document_id, chunk_index)
  WHERE embedding IS NULL;

COMMIT;
