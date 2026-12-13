-- Apply this on a database that was created before sign-in existed.
-- Fresh databases already have these tables from schema.sql and the people from seed.sql.

ALTER TABLE quote ADD COLUMN IF NOT EXISTS consumed_at timestamptz;

CREATE TABLE IF NOT EXISTS app_user (
  user_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  username text NOT NULL UNIQUE,
  password_hash text NOT NULL,
  role text NOT NULL CHECK (role IN ('shop', 'manager')),
  shop_key smallint REFERENCES dim_shop (shop_key),
  display_name text NOT NULL,
  active boolean NOT NULL DEFAULT true,
  failed_attempts integer NOT NULL DEFAULT 0,
  locked_until timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (
    (role = 'shop' AND shop_key IS NOT NULL)
    OR (role = 'manager' AND shop_key IS NULL)
  )
);

CREATE TABLE IF NOT EXISTS app_session (
  session_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  token_hash text NOT NULL UNIQUE,
  user_id bigint NOT NULL REFERENCES app_user (user_id),
  created_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL
);

INSERT INTO dim_shop (shop_key, shop_code, shop_name, zone, address, gstin, credit_limit, payment_term_key) VALUES
  (4, 'adyar', 'Adyar', 'chennai-central', 'Adyar, Chennai', '33DDDDD0000D1Z4', 20000, 4),
  (5, 'velachery', 'Velachery', 'chennai-central', 'Velachery, Chennai', '33EEEEE0000E1Z5', 5000, 1)
ON CONFLICT (shop_code) DO NOTHING;

-- People are added in the database. This file does not insert passwords.
