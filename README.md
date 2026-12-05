# Shop refill

The shopkeeper refills stock from the warehouse by voice. Rahul owns the voice. Vaibhav owns the books. Both use this one repository.

`origin` is https://github.com/agentx07/gemini_hackathon_voice_ai. Commit on your branch, then push. Do not put secrets in the repo.

## Layout

```text
apps/api/app/          Python API
  config.py            reads the root .env
  logging_config.py    JSON logs on stdout
  main.py              HTTP, request id, errors
  turns.py             the two yeses and the phase guard
  understand.py        text stand-in until Gemini
  gemini.py            Rahul wires audio here
  fulfillment.py       Vaibhav's stock, tax, term, credit check
  orders.py            Vaibhav's order, journal, reservation
  payments.py          Vaibhav's cash receipt
  books_mock.py        answers until BOOKS_MODE=db
  contract.py          the JSON fields both sides share
apps/api/sql/          schema.sql and seed.sql
apps/web/src/shop/     Shop floor. Same page on laptop, phone, and iPad
apps/web/src/erp/      Accounts, orders, journal, and history
apps/web/src/manager/  Warehouse desk
docker-compose.yml     Postgres 16
.env.example           copy to .env. .env stays off git
rahul.md               Rahul's tasks
vaibhav.md             Vaibhav's tasks
```

## Run

```powershell
copy .env.example .env
docker compose up -d
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload --port 8000
```

Shop page, from `apps\web`: `npm install` then `npm run dev`. The dev server listens on the laptop network.

- Laptop: `http://localhost:5173`
- Phone or iPad on the same Wi-Fi: `http://<laptop-ip>:5173`
- Books: `/erp` for accounts, orders, journal, and history
- Warehouse desk: `/manager`

Add the shop page to the iPad home screen if you want it to open like an app. It is one website, not a separate store build.

The API writes one JSON line per step. Each line has `request_id`, `message`, and the shop, phase, and order. The key in `.env` is never written to the log.

```powershell
.\.venv\Scripts\python.exe apps\api\test_flow.py
```

## Branches

`rahul/voice-agent` and `vaibhav/warehouse-books` both start from `main`. Commit on your own branch. Do not put secrets in either branch.
