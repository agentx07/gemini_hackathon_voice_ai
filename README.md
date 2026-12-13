# Shop refill

A shopkeeper refills the shop from the warehouse by voice. The person who buys at the counter is not in this system.

There are two logins. The shop till and the manager books do not open each other. A person signs in with a username and password. The shop name is not the password. Passwords are stored only as Argon2id hashes.

One account can be signed in once. A second sign-in while the first is still open is refused. Logging out, or 30 minutes with nothing happening, frees the account. Two different people at the same shop can both be signed in. Meena and Leela are both Anna Nagar.

## Open these

Shop till: [http://localhost:5173/](http://localhost:5173/)

| Person | Username | Lands in |
|---|---|---|
| Meena | `meena` | Anna Nagar |
| Leela | `leela` | Anna Nagar |
| Karthik | `karthik` | T Nagar |
| Divya | `divya` | Kilpauk |
| Rahul Shah | `rahul` | Adyar |
| Vaibhav Shenoy | `vaibhav` | Velachery |

Manager books: [http://localhost:5173/erp](http://localhost:5173/erp)

Arun (`arun`) opens the books. Passwords are not in this repo. On this laptop they stay in `apps/api/local_accounts.json`, which git does not take.

The header says **Mandi House**. That is the warehouse for shops across India. The practice shops on this laptop are in Chennai. Overview, Orders, Journal, and Accounts are on that screen.

The till lists orders already written for that shop. A refill that has not been confirmed yet is not on that list.

On a phone or iPad on the same Wi-Fi, use `http://<laptop-ip>:5173` for the till and `http://<laptop-ip>:5173/erp` for the manager.

## Order flow

1. The shopkeeper says the refill. The till reads it back. Stock and price are not checked yet.
2. The first yes checks warehouse stock, tax, the shop's payment term, and the credit limit. The till then says the total and the due date.
3. The second yes writes the order. The same order is updated if they change it later. A second order is not created.

After that second yes, refresh the manager books. The new order is on Orders. Shops still owe, Sales, and the journal lines move with it.

Anna Nagar already owes against its limit, so a normal rice refill there is refused before a price is spoken. T Nagar is cash on delivery. Kilpauk is on credit with room to order.

## What the manager numbers are

`BOOKS_MODE=mock` is the default. The manager page then shows the stand-in books in memory, plus any refill placed while this API process is running. Those numbers are not read from Postgres.

Set `BOOKS_MODE=db` in `.env` and restart the API when the page should read the database. The database comes from `docker compose up -d` and `apps/api/sql`. On a database created before sign-in, apply `apps/api/sql/002_login.sql` once. That script creates the account tables and does not insert people. Add each person in the database after that. A deploy does not copy passwords into Supabase.

## Run

```powershell
copy .env.example .env
docker compose up -d
.\.venv\Scripts\python.exe -m pip install -r apps\api\requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --host 0.0.0.0 --port 8000
```

Shop and manager pages, from `apps\web`:

```powershell
npm install
npm run dev
```

`npm run dev` is the page on port 5173. The API is port 8000. The dev server proxies `/v1` to the API.

`start.bat` builds the page and serves it from the API at [http://localhost:8000](http://localhost:8000). The manager books are then [http://localhost:8000/erp](http://localhost:8000/erp).

Check the flow:

```powershell
.\.venv\Scripts\python.exe apps\api\test_flow.py
```

The API writes one JSON line per step. Each line has `request_id`, the shop, the phase, and the order. The key in `.env` is never written to the log.

## Layout

```text
apps/api/app/main.py         HTTP routes
apps/api/app/turns.py        the two yeses and the phase guard
apps/api/app/gemini.py       hears one clip
apps/api/app/voice.py        speaks the reply
apps/api/app/erp_read.py     manager books
apps/api/app/books_mock.py   books while BOOKS_MODE=mock
apps/api/app/fulfillment.py  stock, tax, term, credit
apps/api/app/orders.py       the order write and the journal
apps/api/sql/                schema and seed
apps/web/src/shop/           shop till
apps/web/src/erp/            manager books
docker-compose.yml           Postgres 16
.env.example                 copy to .env; .env stays off git
```

`origin` is https://github.com/agentx07/gemini_hackathon_voice_ai. Do not commit `.env`.
