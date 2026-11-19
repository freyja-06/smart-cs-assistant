BEGIN;
ALTER TABLE support_tickets ADD COLUMN IF NOT EXISTS manual_idempotency_key varchar;
ALTER TABLE support_tickets ADD COLUMN IF NOT EXISTS manual_payload_hash varchar;
CREATE UNIQUE INDEX IF NOT EXISTS "UQ_support_tickets_owner_manual_key" ON support_tickets (user_id, manual_idempotency_key);
ALTER TABLE ticket_messages ADD COLUMN IF NOT EXISTS sender_user_id uuid REFERENCES users(id) ON DELETE SET NULL;
COMMIT;
