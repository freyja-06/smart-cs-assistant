BEGIN;

ALTER TABLE public.chat_messages
  ADD COLUMN IF NOT EXISTS mcp_tool_logs jsonb NOT NULL DEFAULT '[]'::jsonb;

COMMIT;
