-- File: docs/database/migrations/20261111_conversations_title_suggested_action.sql
-- Mục đích:
-- 1. Bổ sung cột title cho chat_conversations với giá trị mặc định 'Cuộc trò chuyện mới'.
-- 2. Bổ sung cột suggested_action (jsonb, nullable) cho chat_messages.

BEGIN;

ALTER TABLE public.chat_conversations
  ADD COLUMN IF NOT EXISTS title varchar(255) NOT NULL DEFAULT 'Cuộc trò chuyện mới';

ALTER TABLE public.chat_messages
  ADD COLUMN IF NOT EXISTS suggested_action jsonb;

COMMIT;
