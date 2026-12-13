-- Run once in the Supabase SQL editor on a database that already has schema.sql and seed.sql.
-- Safe to run twice.
CREATE TABLE IF NOT EXISTS conversation_turn (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  session_id text NOT NULL,
  shop_code text NOT NULL,
  order_code text,
  role text NOT NULL CHECK (role IN ('shopkeeper', 'agent')),
  text text NOT NULL,
  text_en text NOT NULL DEFAULT '',
  language text NOT NULL DEFAULT 'en',
  phase text,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversation_turn_session ON conversation_turn (session_id, id);
CREATE INDEX IF NOT EXISTS conversation_turn_shop ON conversation_turn (shop_code, id DESC);
CREATE INDEX IF NOT EXISTS conversation_turn_order ON conversation_turn (order_code) WHERE order_code IS NOT NULL;
