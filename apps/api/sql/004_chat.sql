-- Apply this on a database created before order transcripts existed.
-- Fresh databases already have these tables from schema.sql.
-- The lines are the text of the shop and warehouse turns. Orders stay in fact_order.

CREATE TABLE IF NOT EXISTS conversation (
  conversation_id text PRIMARY KEY,
  shop_key smallint NOT NULL REFERENCES dim_shop (shop_key),
  order_code text REFERENCES fact_order (order_code),
  started_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS conversation_message (
  message_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  conversation_id text NOT NULL REFERENCES conversation (conversation_id),
  shop_key smallint NOT NULL REFERENCES dim_shop (shop_key),
  role text NOT NULL CHECK (role IN ('shop', 'warehouse')),
  body text NOT NULL,
  language text NOT NULL DEFAULT 'en',
  phase text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS conversation_order ON conversation (order_code);
CREATE INDEX IF NOT EXISTS conversation_message_thread ON conversation_message (conversation_id, message_id);
CREATE INDEX IF NOT EXISTS conversation_message_shop_time ON conversation_message (shop_key, created_at);
