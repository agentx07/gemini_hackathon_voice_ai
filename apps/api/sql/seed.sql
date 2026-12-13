-- Tiny demo seed. Prices are before GST. GST rate is 5%.
-- Anna Nagar is 14 days and already owes 19500 against a 20000 limit.
-- T Nagar is cash on delivery. The COD term row carries the 2% discount.

INSERT INTO dim_date (date_key, full_date)
SELECT to_char(d, 'YYYYMMDD')::integer, d::date
FROM generate_series('2026-01-01'::date, '2027-12-31'::date, interval '1 day') AS d;

INSERT INTO dim_payment_term (term_key, code, due_days, discount_pct, kind) VALUES
  (1, 'COD', 0, 2.00, 'cod'),
  (2, 'NET7', 7, 0, 'credit'),
  (3, 'NET10', 10, 0, 'credit'),
  (4, 'NET14', 14, 0, 'credit'),
  (5, 'NET21', 21, 0, 'credit'),
  (6, 'ADVANCE', 0, 0, 'advance');

INSERT INTO dim_shop (shop_key, shop_code, shop_name, zone, address, gstin, credit_limit, payment_term_key) VALUES
  (1, 'anna-nagar', 'Anna Nagar', 'chennai-central', 'Anna Nagar, Chennai', '33AAAAA0000A1Z1', 20000, 4),
  (2, 't-nagar', 'T Nagar', 'chennai-central', 'T Nagar, Chennai', '33BBBBB0000B1Z2', 5000, 1),
  (3, 'kilpauk', 'Kilpauk', 'chennai-central', 'Kilpauk, Chennai', '33CCCCC0000C1Z3', 20000, 4),
  (4, 'adyar', 'Adyar', 'chennai-central', 'Adyar, Chennai', '33DDDDD0000D1Z4', 20000, 4),
  (5, 'velachery', 'Velachery', 'chennai-central', 'Velachery, Chennai', '33EEEEE0000E1Z5', 5000, 1);

INSERT INTO dim_product (product_key, sku, product_name, unit, price_ex_gst, cost_ex_gst, gst_rate) VALUES
  (1, 'RICE', 'Rice', 'kg', 80, 60, 0.05),
  (2, 'DAL', 'Dal', 'kg', 70, 50, 0.05),
  (3, 'OIL', 'Oil', 'l', 200, 150, 0.05),
  (4, 'SOAP', 'Soap', 'pc', 20, 12, 0.05);

INSERT INTO dim_product_alias (alias, product_key) VALUES
  ('rice', 1), ('chawal', 1), ('arisi', 1),
  ('dal', 2),
  ('oil', 3),
  ('soap', 4);

INSERT INTO dim_warehouse (warehouse_key, warehouse_name) VALUES (1, 'Mandi House');

INSERT INTO dim_vendor (vendor_key, vendor_name, approved) VALUES
  (1, 'Full Supply Co', true),
  (2, 'Partial And Dear Co', true);

INSERT INTO dim_account (account_key, code, account_name, account_type) VALUES
  (1, 'CASH', 'Cash', 'asset'),
  (2, 'AR', 'Accounts receivable', 'asset'),
  (3, 'INV', 'Inventory', 'asset'),
  (4, 'SALES', 'Sales', 'income'),
  (5, 'DISC', 'Sales discount', 'income'),
  (6, 'DELIVERY', 'Delivery income', 'income'),
  (7, 'CGST', 'CGST payable', 'liability'),
  (8, 'SGST', 'SGST payable', 'liability'),
  (9, 'COGS', 'COGS', 'expense');

INSERT INTO inventory_balance (product_key, warehouse_key, on_hand, reserved) VALUES
  (1, 1, 500, 0),
  (2, 1, 200, 0),
  (3, 1, 80, 0),
  (4, 1, 2, 0);

INSERT INTO delivery_rules (zone, sla_days, fee_ex_gst, delivery_cost, capacity_per_day) VALUES
  ('chennai-central', 1, 100, 70, 20),
  ('chennai-central', 2, 100, 70, 20),
  ('chennai-central', 4, 80, 50, 20);

INSERT INTO vendor_offers (vendor_key, product_key, qty_available, lead_days, unit_cost, transport_cost) VALUES
  (1, 4, 100, 2, 13, 40),
  (2, 4, 3, 2, 30, 80);

INSERT INTO budgets (product_key, max_landed_cost_per_unit) VALUES
  (1, 70), (2, 60), (3, 170), (4, 18);

-- Old unpaid invoice so Anna Nagar is over the limit for a normal rice refill.
INSERT INTO fact_journal (journal_id, line_no, date_key, account_key, shop_key, order_code, debit, credit, memo) VALUES
  ('J-OLD', 1, 20261201, 2, 1, NULL, 19500, 0, 'Opening unpaid invoice'),
  ('J-OLD', 2, 20261201, 4, 1, NULL, 0, 19500, 'Opening unpaid invoice');

-- Sign-in people are not seeded here. Add each person in the database after the tables exist.
