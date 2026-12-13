-- Live star schema. Vaibhav loads this into the Docker Postgres.
-- Dimensions describe the shop, product, and payment term.
-- Facts record the order, the journal, the payment, and stock movement.

CREATE TABLE dim_date (
  date_key integer PRIMARY KEY,
  full_date date NOT NULL UNIQUE
);

CREATE TABLE dim_payment_term (
  term_key smallint PRIMARY KEY,
  code text NOT NULL UNIQUE,
  due_days integer NOT NULL,
  discount_pct numeric(5, 2) NOT NULL,
  kind text NOT NULL CHECK (kind IN ('credit', 'cod', 'advance'))
);

CREATE TABLE dim_shop (
  shop_key smallint PRIMARY KEY,
  shop_code text NOT NULL UNIQUE,
  shop_name text NOT NULL,
  zone text NOT NULL,
  address text NOT NULL,
  gstin text NOT NULL,
  credit_limit numeric(14, 2) NOT NULL,
  payment_term_key smallint NOT NULL REFERENCES dim_payment_term (term_key)
);

CREATE TABLE dim_product (
  product_key smallint PRIMARY KEY,
  sku text NOT NULL UNIQUE,
  product_name text NOT NULL,
  unit text NOT NULL CHECK (unit IN ('kg', 'l', 'pc')),
  price_ex_gst numeric(14, 2) NOT NULL,
  cost_ex_gst numeric(14, 2) NOT NULL,
  gst_rate numeric(6, 4) NOT NULL
);

CREATE TABLE dim_product_alias (
  alias text PRIMARY KEY,
  product_key smallint NOT NULL REFERENCES dim_product (product_key)
);

CREATE TABLE dim_warehouse (
  warehouse_key smallint PRIMARY KEY,
  warehouse_name text NOT NULL
);

CREATE TABLE dim_vendor (
  vendor_key smallint PRIMARY KEY,
  vendor_name text NOT NULL,
  approved boolean NOT NULL
);

CREATE TABLE dim_account (
  account_key smallint PRIMARY KEY,
  code text NOT NULL UNIQUE,
  account_name text NOT NULL,
  account_type text NOT NULL
);

CREATE TABLE fact_order (
  order_code text PRIMARY KEY,
  shop_key smallint NOT NULL REFERENCES dim_shop (shop_key),
  term_key smallint NOT NULL REFERENCES dim_payment_term (term_key),
  order_date_key integer NOT NULL REFERENCES dim_date (date_key),
  due_date_key integer NOT NULL REFERENCES dim_date (date_key),
  status text NOT NULL CHECK (status IN ('placed', 'awaiting_payment', 'closed', 'cancelled')),
  version integer NOT NULL,
  delivery_date_key integer NOT NULL REFERENCES dim_date (date_key),
  sla_days integer NOT NULL CHECK (sla_days IN (1, 2, 4)),
  source text NOT NULL CHECK (source IN ('warehouse', 'vendor')),
  vendor_key smallint REFERENCES dim_vendor (vendor_key)
);

CREATE TABLE fact_order_line (
  order_code text NOT NULL REFERENCES fact_order (order_code),
  product_key smallint NOT NULL REFERENCES dim_product (product_key),
  qty numeric(14, 3) NOT NULL,
  unit_price_ex_gst numeric(14, 2) NOT NULL,
  discount numeric(14, 2) NOT NULL,
  delivery_ex_gst numeric(14, 2) NOT NULL,
  cgst numeric(14, 2) NOT NULL,
  sgst numeric(14, 2) NOT NULL,
  line_total numeric(14, 2) NOT NULL,
  PRIMARY KEY (order_code, product_key)
);

CREATE TABLE fact_order_event (
  event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  order_code text NOT NULL REFERENCES fact_order (order_code),
  version integer NOT NULL,
  event_type text NOT NULL,
  before_state jsonb,
  after_state jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE fact_journal (
  journal_line_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  journal_id text NOT NULL,
  line_no integer NOT NULL,
  date_key integer NOT NULL REFERENCES dim_date (date_key),
  account_key smallint NOT NULL REFERENCES dim_account (account_key),
  shop_key smallint REFERENCES dim_shop (shop_key),
  order_code text,
  debit numeric(14, 2) NOT NULL DEFAULT 0,
  credit numeric(14, 2) NOT NULL DEFAULT 0,
  memo text NOT NULL DEFAULT '',
  CHECK ((debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0))
);

CREATE INDEX fact_journal_shop_account ON fact_journal (shop_key, account_key);

CREATE TABLE fact_payment (
  payment_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  order_code text NOT NULL REFERENCES fact_order (order_code),
  shop_key smallint NOT NULL REFERENCES dim_shop (shop_key),
  date_key integer NOT NULL REFERENCES dim_date (date_key),
  amount numeric(14, 2) NOT NULL CHECK (amount > 0),
  method text NOT NULL
);

CREATE TABLE inventory_balance (
  product_key smallint NOT NULL REFERENCES dim_product (product_key),
  warehouse_key smallint NOT NULL REFERENCES dim_warehouse (warehouse_key),
  on_hand numeric(14, 3) NOT NULL,
  reserved numeric(14, 3) NOT NULL DEFAULT 0,
  PRIMARY KEY (product_key, warehouse_key)
);

CREATE TABLE fact_stock_movement (
  movement_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  product_key smallint NOT NULL REFERENCES dim_product (product_key),
  warehouse_key smallint NOT NULL REFERENCES dim_warehouse (warehouse_key),
  order_code text,
  date_key integer NOT NULL REFERENCES dim_date (date_key),
  qty numeric(14, 3) NOT NULL,
  movement text NOT NULL CHECK (movement IN ('reserve', 'release', 'issue'))
);

CREATE TABLE delivery_rules (
  zone text NOT NULL,
  sla_days integer NOT NULL CHECK (sla_days IN (1, 2, 4)),
  fee_ex_gst numeric(14, 2) NOT NULL,
  delivery_cost numeric(14, 2) NOT NULL,
  capacity_per_day integer NOT NULL,
  PRIMARY KEY (zone, sla_days)
);

CREATE TABLE vendor_offers (
  vendor_key smallint NOT NULL REFERENCES dim_vendor (vendor_key),
  product_key smallint NOT NULL REFERENCES dim_product (product_key),
  qty_available numeric(14, 3) NOT NULL,
  lead_days integer NOT NULL,
  unit_cost numeric(14, 2) NOT NULL,
  transport_cost numeric(14, 2) NOT NULL,
  PRIMARY KEY (vendor_key, product_key)
);

CREATE TABLE budgets (
  product_key smallint PRIMARY KEY REFERENCES dim_product (product_key),
  max_landed_cost_per_unit numeric(14, 2) NOT NULL
);

CREATE TABLE fact_manager_review (
  review_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  shop_key smallint NOT NULL REFERENCES dim_shop (shop_key),
  product_key smallint NOT NULL REFERENCES dim_product (product_key),
  vendor_key smallint NOT NULL REFERENCES dim_vendor (vendor_key),
  landed_cost numeric(14, 2) NOT NULL,
  approved_max numeric(14, 2) NOT NULL,
  decision text CHECK (decision IN ('approve', 'reject'))
);

-- Idempotency: the same client_turn_id returns the stored result, never a second order.
CREATE TABLE turn_log (
  client_turn_id text PRIMARY KEY,
  order_code text,
  result jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Everything said at the till and every reply, for the shop and the manager.
-- text is in the language spoken. text_en is the English line shown in brackets.
CREATE TABLE conversation_turn (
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
CREATE INDEX conversation_turn_session ON conversation_turn (session_id, id);
CREATE INDEX conversation_turn_shop ON conversation_turn (shop_code, id DESC);
CREATE INDEX conversation_turn_order ON conversation_turn (order_code) WHERE order_code IS NOT NULL;

-- Quotes from check_refill. commit_order posts exactly this quote.
CREATE TABLE quote (
  quote_id text PRIMARY KEY,
  shop_key smallint NOT NULL REFERENCES dim_shop (shop_key),
  product_key smallint NOT NULL REFERENCES dim_product (product_key),
  qty numeric(14, 3) NOT NULL,
  days integer NOT NULL CHECK (days IN (1, 2, 4)),
  term_key smallint NOT NULL REFERENCES dim_payment_term (term_key),
  order_code text,
  base_version integer,
  source text NOT NULL CHECK (source IN ('warehouse', 'vendor')),
  vendor_key smallint REFERENCES dim_vendor (vendor_key),
  delivery_date_key integer NOT NULL REFERENCES dim_date (date_key),
  due_date_key integer NOT NULL REFERENCES dim_date (date_key),
  goods_ex_gst numeric(14, 2) NOT NULL,
  discount numeric(14, 2) NOT NULL,
  delivery_ex_gst numeric(14, 2) NOT NULL,
  cgst numeric(14, 2) NOT NULL,
  sgst numeric(14, 2) NOT NULL,
  total numeric(14, 2) NOT NULL,
  landed_cost numeric(14, 2),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE SEQUENCE order_code_seq START 1025;
CREATE SEQUENCE journal_seq START 1;
