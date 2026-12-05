# Vaibhav — warehouse, books, and database

Local stack is created. GitHub push is waiting until the new account you are creating exists. Schema and seed are already in `apps/api/sql/`. The voice side calls your two functions through a mock until you replace that mock.

## Your tasks

- [x] Docker Compose Postgres
- [x] `schema.sql` and `seed.sql` for the star schema, GST, terms, and the Anna Nagar debt
- [ ] `docker compose up -d`, then load the SQL
- [ ] Implement `check_refill` in `fulfillment.py` against Postgres
- [ ] Implement `commit_order` in `orders.py` as one transaction
- [ ] Credit block, COD 2% discount, and the 10 kg to 20 kg update on the same order
- [ ] `record_payment` and mark delivered
- [ ] Point `erp_read.py` at Postgres so `/erp` shows the same accounts, orders, journal, and history
- [ ] Manager page: PIN, vendor review, payment, delivered

You own stock, vendors, GST, payment terms, credit limits, the order write, and payments. Rahul owns the microphone, Gemini, and the shop conversation. He calls three functions. You implement those functions. You do not call Gemini and you do not parse audio.

Read this whole file before writing code. Rahul has the same shared rules in `rahul.md`.

## What we are building

A shopkeeper holds one button and refills the shop from the warehouse. You never see that button. You see a confirmed request: shop, product words, quantity, unit, and days. You return a quote or a block. On a second call you write the order, the journal, and the stock reservation in one database transaction.

The shop's payment term is fixed on the shop. You do not ask the shopkeeper to pick COD or 14 days. You read `dim_shop.payment_term_key`.

Terms that exist: COD, NET7, NET10, NET14, NET21, ADVANCE. COD has a 2% discount on goods before GST. The other terms have no discount. Due date is the confirm date plus `due_days`. COD and ADVANCE use 0 days.

GST in the seed is 5%, which is 2.5% CGST and 2.5% SGST. Prices on `dim_product` are before tax. The shop and the warehouse are in the same state.

If open receivables plus this credit invoice exceed `dim_shop.credit_limit`, you refuse the quote. COD and advance do not add to credit exposure. They are still refused when the shop is already over the limit.

A change from 10 kg to 20 kg on an order that is placed, not delivered, updates that same order. The term and the due date stay. You post a journal for the difference only. If the extra quantity is not available, you change nothing.

A delivered order is closed. The next refill is a new order id. Rahul will only ask you to amend when he sends `active_order_code` and the status is still `placed`.

## Who owns which files

You create and edit only these:

- `apps/api/sql/schema.sql`
- `apps/api/sql/seed.sql`
- `apps/api/app/db.py`
- `apps/api/app/fulfillment.py` — `check_refill`
- `apps/api/app/orders.py` — `commit_order` and cancel of an open order
- `apps/api/app/payments.py` — record a payment
- `apps/api/app/erp_read.py` — accounts, orders, journal, and history from Postgres
- `apps/web/src/manager/` — PIN, reviews, record payment, mark delivered
- `apps/web/src/erp/` — the books screens. They already call `GET /v1/erp`. You keep that response shape and fill it from the database

Rahul owns `gemini.py`, `prompt.py`, `phases.py`, `turns.py`, and `apps/web/src/shop/`.

`docker-compose.yml` and `.env.example` are in the repo. Both of you copy `.env.example` to `.env`. `.env` is gitignored. If the database port or the password must change, change `docker-compose.yml` and `.env.example` together and tell Rahul.

Do not edit his files. If the JSON below is wrong, message him, change `rahul.md` and `vaibhav.md` in one commit, and both pull.

## Install on your machine

- Git
- Docker Desktop
- Python 3.12
- Node.js 20, only when you start the manager page

You do not need a Gemini key.

```powershell
git clone https://github.com/NEW_ACCOUNT/gemini-hackathon.git
cd gemini-hackathon
git checkout vaibhav/warehouse-books
docker compose up -d
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r apps/api/requirements.txt
copy .env.example .env
```

Set `BOOKS_MODE=db` in your `.env`. Leave `GEMINI_API_KEY` empty.

Your git name, once, on your own PC. Use the email on the new GitHub account:

```powershell
git config --global user.name "Vaibhav"
git config --global user.email "THE_EMAIL_ON_THE_NEW_GITHUB_ACCOUNT"
```

You are creating that new GitHub account. It will own the repo. Do not use a McKinsey org. After the account exists, create an empty private repo named `gemini-hackathon` with no README, then tell Rahul the URL. He pushes the local project. You accept the collaborator invite and clone. You do not send a password.

Your branch is `vaibhav/warehouse-books`. His is `rahul/voice-agent`. You do not commit on `main` and you do not commit on his branch.

Every time you sit down:

```powershell
git checkout vaibhav/warehouse-books
git fetch origin
git merge origin/main
```

Push and open a pull request into `main` on the GitHub website.

## Database you build

One Postgres in Docker. This is the live star schema. There is no second reporting database and no Redis.

Dimensions:

- `dim_date` — `date_key` as YYYYMMDD, seeded for 2026 and 2027
- `dim_shop` — code, name, zone, address, gstin, credit_limit, payment_term_key
- `dim_product` — sku, name, unit `kg` or `l` or `pc`, price_ex_gst, cost_ex_gst, gst_rate
- `dim_product_alias` — alias, product_key. Include rice, chawal, arisi, dal, oil, soap
- `dim_payment_term` — code, due_days, discount_pct, kind `credit` or `cod` or `advance`
- `dim_warehouse` — one warehouse
- `dim_vendor` — name, approved
- `dim_account` — Cash, AR, Inventory, Sales, Sales discount, Delivery income, CGST, SGST, COGS

Facts and balances:

- `fact_order` — current refill. Updated in place on an amendment. `term_key` and `due_date_key` do not change
- `fact_order_line` — one product line, updated in place
- `fact_order_event` — append only, before JSON and after JSON
- `fact_journal` — append only, debit and credit lines
- `fact_payment` — append only
- `fact_stock_movement` — append only
- `inventory_balance` — on_hand and reserved, the table `check_refill` reads for speed
- `fact_manager_review` — vendor over budget

Also operational, not dimensions: `delivery_rules` (days 1, 2, or 4, fee, our delivery cost, capacity), `vendor_offers` (full quantity, lead days, unit cost, transport), `budgets` (max landed cost per unit), `sessions` if you need them for the manager poll. Rahul stores the voice phase. You store orders.

Seed:

- Anna Nagar, term NET14, credit limit 20000, and an old unpaid AR journal of 19500 so a new rice order is blocked
- T Nagar, term COD, credit limit 5000, no old debt
- Rice per kg, price 80 ex GST, cost 60. Dal per kg. Oil per litre. Soap per piece. GST rate 0.05 on each
- Warehouse stock enough for rice and dal. One SKU short, so the vendor path runs
- Vendor A can supply that SKU in full, inside the budget, inside the deadline
- Vendor B has only part of it, or is over the budget. You skip a partial offer. Over budget writes `fact_manager_review` and returns `needs_manager` with no prices the shop should hear
- COD row: due_days 0, discount_pct 2, kind cod
- ADVANCE row: due_days 0, discount_pct 0, kind advance
- NET7, NET10, NET14, NET21: discount_pct 0, kind credit, due_days 7, 10, 14, 21

## The three functions Rahul calls

```python
def check_refill(shop_code: str, slots: dict, active_order_code: str | None) -> dict:
    ...

def commit_order(shop_code: str, quote_id: str, client_turn_id: str) -> dict:
    ...

def cancel_open(shop_code: str, order_code: str | None) -> dict:
    ...
```

`slots` is `{ "product_text": "rice", "qty": 10, "unit": "kg", "days": 1 }`.

`check_refill` does the lookup. It does not reserve stock and it does not post a journal. Save the quote under `quote_id` so `commit_order` can post that exact quote. A quote expires if the slots change.

Happy path JSON, Anna Nagar would be blocked by the seed debt. Use a shop you add for the happy path, or temporarily lower the old invoice in a test, but keep one test that expects the block. The shape Rahul speaks:

```json
{
  "ok": true,
  "phase": "quoted",
  "quote_id": "q_123",
  "summary": {
    "product_name": "Rice",
    "qty": 10,
    "unit": "kg",
    "days": 1,
    "shop_name": "Anna Nagar"
  },
  "money": {
    "goods_ex_gst": 800,
    "discount": 0,
    "delivery_ex_gst": 100,
    "cgst": 22.5,
    "sgst": 22.5,
    "total": 945,
    "currency": "INR"
  },
  "payment": {
    "term_code": "NET14",
    "due_days": 14,
    "due_date": "2026-12-19",
    "kind": "credit"
  }
}
```

Math for that quote: goods 800, delivery 100, GST 5% of 900 = 45, so CGST 22.50 and SGST 22.50, total 945. Due date is the confirm day plus 14. The sample uses confirm day 5 Dec 2026.

T Nagar COD for the same rice: discount 16, taxable goods 784, delivery 100, GST 5% of 884 = 44.20, total 928.20. `term_code` COD, `due_days` 0, `kind` cod.

Credit block:

```json
{
  "ok": false,
  "reason": "credit_limit",
  "say": { "balance": 19500, "limit": 20000, "currency": "INR" }
}
```

Do not put vendor landed cost, margin, or warehouse cost in this JSON. The manager endpoint can return those.

`commit_order` is one transaction.

First order: insert `fact_order` and line, version 1, status `placed`. Append `fact_order_event`. Append the journal. Increase `reserved`. Store `client_turn_id`. Commit.

Journal for the 945 quote, plus cost Rs 60 per kg:

| Account | Debit | Credit |
|---|---:|---:|
| Accounts receivable | 945.00 | |
| Sales | | 800.00 |
| Delivery income | | 100.00 |
| CGST payable | | 22.50 |
| SGST payable | | 22.50 |
| COGS | 600.00 | |
| Inventory | | 600.00 |

COD adds a debit to Sales discount of 16 and a credit to Sales of 800, with GST on 884.

The same `client_turn_id` returns the existing order and does not insert again.

Amendment: `SELECT fact_order FOR UPDATE`. Status must be `placed`. Term and due date stay. Recompute from the new quote. Set version 2. Append an event with before and after. Append a journal for the difference only. For 10 kg to 20 kg on the NET14 rice quote, the difference is total 1785 minus 945 = 840: debit AR 840, credit sales 800, credit CGST 20, credit SGST 20, debit COGS 600, credit inventory 600, reserve 10 kg more. If they already paid 945, the open balance is 840. If the extra 10 kg is not available, `check_refill` returns `not_enough_to_amend` and `commit_order` is never called. You still guard `commit_order` so a stale quote cannot update the row.

`cancel_open` on a placed order that has not been delivered: status cancelled, release reservation, append a reversing journal. A missing draft returns ok and an empty order.

ADVANCE: `commit_order` sets status `awaiting_payment`. Dispatch stays closed until payments for that order cover the total. COD and credit terms can be dispatched before payment. COD cash is recorded at delivery.

## Payment and manager page

`record_payment(order_code, amount, method)` appends `fact_payment` and posts debit Cash, credit Accounts receivable. Amount cannot exceed the open balance.

Manager page, 4 digit PIN, bcrypt hash in the database, 30 minute session:

- List `fact_manager_review` with landed cost, approved max, gap, and margin
- Approve or reject. Approve does not place the order. Rahul still has to get the price yes
- Record payment
- Mark delivered, which sets status `closed`

Shop responses from Rahul's poll must not include vendor cost. Your manager GET can include it.

## Check order inside `check_refill`

1. Resolve alias. Unknown word returns `missing_product`.
2. If `active_order_code` is set, load that order. Term stays. This is an amendment check.
3. Credit: AR balance is the sum of AR journal debits minus credits for that shop. Credit terms add the new total to that balance and compare with `credit_limit`. Over the limit returns `credit_limit`.
4. `inventory_balance.on_hand - reserved` must cover the full quantity. On an amendment, the quantity already reserved for this order still counts as available to this order.
5. Delivery rule for the shop zone must fit 1, 2, or 4 days and the days they asked, and the day must have capacity.
6. If the warehouse is short, read approved vendor offers with `qty_available >= requested` and `lead_days <= days`, cheapest landed cost first. Skip partial offers.
7. If landed cost is inside the budget, the shop still pays the normal list price, plus COD discount if that is their term, plus GST. If it is over, insert a review and return `needs_manager` with no money object.

## Your build order

1. Load the database. From the project folder:

```powershell
docker compose up -d
Get-Content apps\api\sql\schema.sql -Raw | docker compose exec -T postgres psql -U refill -d refill
Get-Content apps\api\sql\seed.sql -Raw | docker compose exec -T postgres psql -U refill -d refill
```
2. `check_refill` for T Nagar rice, 10 kg, 1 day. Expect total 928.20 and COD.
3. A NET14 shop that is under the limit. Expect total 945 and due date confirm plus 14.
4. Anna Nagar seed. Expect `credit_limit` and no money object.
5. `commit_order`, then the same `client_turn_id` again. One order row.
6. Amendment to 20 kg. Same order code, version 2, journal difference 840 on the NET14 rice numbers, term unchanged.
7. Amendment when the extra kg is missing. Version stays 1.
8. Vendor full-quantity path, then the over-budget review.
9. `record_payment` and mark delivered.
10. Manager page for PIN, review, payment, delivered.

Write tests as plain Python that call the functions. You do not need audio.

## Done when

Those ten steps pass on a fresh `docker compose` database. Rahul can switch `BOOKS_MODE=db` and his voice will speak your totals.

## How we combine

Open the pull request into `main` when the tests pass. He will point his mock at your three functions. If a field name differs from this file, change your code to this contract, or agree with him and edit both md files in one commit before either of you continues.
