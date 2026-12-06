BEGIN;

CREATE TABLE IF NOT EXISTS ticket_confirmations (
  confirmation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  proposal_id uuid NOT NULL UNIQUE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  conversation_id uuid NULL REFERENCES chat_conversations(id) ON DELETE SET NULL,
  payload jsonb NOT NULL,
  payload_hash varchar(64) NOT NULL,
  status varchar(32) NOT NULL DEFAULT 'pending',
  ticket_id uuid NULL REFERENCES support_tickets(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

COMMIT;
