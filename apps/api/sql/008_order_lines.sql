-- The quote keeps every product, and commit writes one fact_order_line per product.
-- Run this once on a database created before multi-item orders. Safe to run again.

ALTER TABLE quote ADD COLUMN IF NOT EXISTS lines jsonb;
