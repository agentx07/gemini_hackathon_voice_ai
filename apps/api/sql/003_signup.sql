-- Sign-up storage for a database that already has shops and app_user.
-- Run this once in the Supabase SQL editor. It does not insert people.
-- A shop row and a user row are written only after the 6-digit code is accepted.

ALTER TABLE app_user ADD COLUMN IF NOT EXISTS email text;

CREATE TABLE IF NOT EXISTS pending_signup (
  pending_id text PRIMARY KEY,
  username text NOT NULL,
  password_hash text NOT NULL,
  email text NOT NULL,
  display_name text NOT NULL,
  shop_name text NOT NULL,
  shop_code text NOT NULL,
  gstin text NOT NULL,
  street text NOT NULL,
  state_name text NOT NULL,
  area text NOT NULL,
  code_hash text NOT NULL,
  attempts integer NOT NULL DEFAULT 0,
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS dim_shop_gstin_unique ON dim_shop (gstin);
