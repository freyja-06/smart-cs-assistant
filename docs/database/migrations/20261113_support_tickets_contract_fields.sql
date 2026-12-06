-- File: docs/database/migrations/20261113_support_tickets_contract_fields.sql
-- Mục đích:
-- 1. Bổ sung các cột: ticket_code, subject, product_model, mcp_tool_logs cho bảng support_tickets.
-- 2. Backfill dữ liệu cho existing rows (subject, ticket_code).
-- 3. Đặt NOT NULL cho ticket_code, subject và thêm UNIQUE constraint cho ticket_code.
-- 4. Chuyển product_id thành nullable (DROP NOT NULL).
-- 5. Gộp steps_already_tried cũ vào issue_description rồi mới xóa cột.

BEGIN;

ALTER TABLE public.support_tickets
  ADD COLUMN IF NOT EXISTS ticket_code varchar(32),
  ADD COLUMN IF NOT EXISTS subject varchar(255),
  ADD COLUMN IF NOT EXISTS product_model varchar(100),
  ADD COLUMN IF NOT EXISTS mcp_tool_logs jsonb NOT NULL DEFAULT '[]'::jsonb;

-- Backfill existing rows
UPDATE public.support_tickets
SET
  subject = COALESCE(subject, left(issue_description, 255)),
  ticket_code = COALESCE(ticket_code, 'TK-LEGACY-' || left(id::text, 8))
WHERE ticket_code IS NULL OR subject IS NULL;

ALTER TABLE public.support_tickets
  ALTER COLUMN ticket_code SET NOT NULL,
  ALTER COLUMN subject SET NOT NULL;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'UQ_support_tickets_ticket_code'
  ) THEN
    ALTER TABLE public.support_tickets
      ADD CONSTRAINT "UQ_support_tickets_ticket_code" UNIQUE (ticket_code);
  END IF;
END $$;

ALTER TABLE public.support_tickets
  ALTER COLUMN product_id DROP NOT NULL;

DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'support_tickets'
      AND column_name = 'steps_already_tried'
  ) THEN
    UPDATE public.support_tickets
    SET issue_description = issue_description || E'\n\nCác bước đã thử:\n' || steps_already_tried
    WHERE steps_already_tried IS NOT NULL
      AND btrim(steps_already_tried) <> ''
      AND position(steps_already_tried IN issue_description) = 0;
  END IF;
END $$;

ALTER TABLE public.support_tickets
  DROP COLUMN IF EXISTS steps_already_tried;

COMMIT;
