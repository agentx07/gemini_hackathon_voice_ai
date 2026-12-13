-- People for a database that already has shops 1 to 5.
-- Run this once in the Supabase SQL editor. Running it again resets these seven logins.
-- The app checks an Argon2id hash. Postgres cannot create that hash, so the hashes are already here.
-- This file does not contain the passwords. It does not run seed.sql.

INSERT INTO app_user (username, password_hash, role, shop_key, display_name)
VALUES
  ('meena', '$argon2id$v=19$m=19456,t=2,p=1$OGdv9mEIeCpO9NwXcvwrsg$Fv+Q4z17b1AP3ruLk5XuwOppV1LkGH/SuBvhcrw+eQs', 'shop', 1, 'Meena'),
  ('leela', '$argon2id$v=19$m=19456,t=2,p=1$3Vrezr/QYO++zA0wqhB7jA$Y9Be0MEbRuGQDsFuPuGkuA9Ya68fT92T49KOcqW1GMQ', 'shop', 1, 'Leela'),
  ('karthik', '$argon2id$v=19$m=19456,t=2,p=1$VGqojgTyI5x7aO9/OEsg2w$4gxvB/MXPkTO4ZmNItTpjIh37WMcZ75F3J7N87wkBgE', 'shop', 2, 'Karthik'),
  ('divya', '$argon2id$v=19$m=19456,t=2,p=1$5vlbiyV+V8KHpRJcJBizfw$BJehKiUyQ/9eCbN3ZIYAICOv4yTLamZuPvYVNJbesyA', 'shop', 3, 'Divya'),
  ('rahul', '$argon2id$v=19$m=19456,t=2,p=1$QadESx+cfQ9qgIirdhPlKg$nYbyFOzTHFTfEgAdoUFo/J28VTwlya113GwfpVLydxo', 'shop', 4, 'Rahul Shah'),
  ('vaibhav', '$argon2id$v=19$m=19456,t=2,p=1$+UDaMOzsF64M2ZjzvHtYDA$w8eisbMq5RBrMadM7dknJxhb3QBIOsMZ/JWhXnRnDjs', 'shop', 5, 'Vaibhav Shenoy'),
  ('arun', '$argon2id$v=19$m=19456,t=2,p=1$sQ7VcEm0ySwS7MuniSvriA$0mGAGCRetzVNgL7D3NoiW7siDIwu0YakOub3j49EJkU', 'manager', NULL, 'Arun')
ON CONFLICT (username) DO UPDATE
SET password_hash = EXCLUDED.password_hash,
    role = EXCLUDED.role,
    shop_key = EXCLUDED.shop_key,
    display_name = EXCLUDED.display_name,
    active = true,
    failed_attempts = 0,
    locked_until = NULL;
