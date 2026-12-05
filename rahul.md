# Rahul — voice agent

Local stack is created. GitHub push is waiting for Vaibhav’s new account. You work on the voice files below. He works on the database files. You meet at `check_refill` and `commit_order`.

## Your tasks

- [x] Shop page for laptop, phone, and iPad, with Books and Desk links
- [x] Phase machine and the two yeses, with a text stand-in so the flow runs before Gemini
- [x] `feature/voice-agent` hears a clip through Gemini and keeps the phase guard
- [x] Hold to talk records the mic and posts `/v1/turns/audio`
- [ ] Put `GEMINI_API_KEY` in `.env` and try one real clip on the phone
- [ ] Speak the reply with a Hindi or Tamil voice when the phone has one
- [ ] Unclear yes stays in the same phase
- [ ] Switch `BOOKS_MODE=db` only after his pull request is on main

You own the ears, the mouth, and the conversation. Vaibhav owns the warehouse, the money, and the database. You call his functions. You do not write stock, GST, journals, or payment terms yourself.

Read this whole file before writing code. Vaibhav has the same shared rules in `vaibhav.md`.

## What we are building

A shopkeeper holds one button and refills the shop from the warehouse. Rice, dal, oil, soap. Hinglish, Tamil, or English. The person who walks into the shop and buys at the counter is not in this system.

Two yeses, in this order:

1. We repeat the request. "10 kg rice, tomorrow, to this shop. Is that right?" Nothing is looked up before this yes.
2. Only after that yes do we check stock, tax, the shop's payment term, and the credit limit. Then we say the total and the due date. The second yes writes the order.

If ORD-1025 is already placed and they want 20 kg, it is the same order. The payment term and the due date stay. Vaibhav updates the row, the journal, and the reservation. You only run the same two yeses again.

## Who owns which files

You create and edit only these:

- `apps/api/app/gemini.py` — one Gemini Flash call, audio in, tool calls
- `apps/api/app/prompt.py` — language rules and "speak only tool numbers"
- `apps/api/app/phases.py` — the phase guard
- `apps/api/app/turns.py` — `POST /v1/turns`
- `apps/web/src/shop/` — hold-to-talk page, large text, 30 minute lock

Vaibhav owns:

- `docker-compose.yml` is already on main. He owns SQL, seed, fulfillment, orders, payments, and the manager page.
- `apps/api/sql/`
- `apps/api/app/db.py`
- `apps/api/app/fulfillment.py`
- `apps/api/app/orders.py`
- `apps/api/app/payments.py`
- `apps/web/src/manager/`

Neither of you edits the other person's files. If the contract below is wrong, message each other, change both md files in one small commit, and both pull it.

## Install on your machine

- Git (already on this PC)
- Docker Desktop, then from the project folder: `docker compose up -d`
- Python 3.12
- Node.js 20
- A Gemini API key from the billing account

```powershell
cd "C:\Users\Rahul Rajesh Shah\OD-McK\Documents\gemini hackathon"
copy .env.example .env
.\.venv\Scripts\Activate.ps1
pip install -r apps/api/requirements.txt
cd apps\web
npm install
```

Put the real key in the root `.env`. Never commit `.env`. `BOOKS_MODE=mock` until Vaibhav's first merge, then set `BOOKS_MODE=db`.

`GEMINI_MODEL` stays a fast Flash model. If the key rejects the name, change only that variable.

## Git

Paused on purpose. Vaibhav is creating a new GitHub account. That account will own the repository. Do not create a McKinsey repo. Do not push this folder anywhere until he sends the new username and the repo URL.

The folder is already a local git repo, with `main`, `rahul/voice-agent`, and `vaibhav/warehouse-books`. There is no remote. The first commit picked up `rahul_rajesh_shah@external.mckinsey.com` only because git had no email set. We rewrite that author before the first push to the new account.

When the new account exists, send the repo URL. Still do not send a password.

Push, after that remote exists:

```powershell
git remote add origin https://github.com/YOUR_USER/gemini-hackathon.git
git push -u origin main
git push -u origin rahul/voice-agent
git push -u origin vaibhav/warehouse-books
```

GitHub will ask you to sign in in the browser. That login stays on your machine.

Your branch is `rahul/voice-agent`, created from `main`. His is `vaibhav/warehouse-books`, from the same commit. You do not commit on `main`. You do not commit on his branch.

Every time you sit down:

```powershell
git checkout rahul/voice-agent
git fetch origin
git merge origin/main
```

When a slice works, push your branch and open a pull request into `main` on the GitHub website. He does the same from his branch. After either PR merges, the other person merges `origin/main` before continuing.

Install GitHub CLI later if you want PRs from the terminal: `winget install GitHub.cli`, then `gh auth login`.

## Shared contract you must speak, not invent

Phases, in order: `collecting`, `awaiting_summary_yes`, `quoted`, `needs_manager`, `placed`, `awaiting_amend_yes`, `quoted_amendment`, `closed`.

A credit-limit block stays in `collecting` and returns `reason: credit_limit`. You say the balance and the limit. You do not offer a price.

Gemini tools, only these four. Vaibhav does not see Gemini. He sees the Python calls you make after a tool.

| Tool | You may run the books call when |
|---|---|
| `update_slots` | Always. Saves product text, qty, unit, days. No books call |
| `confirm_summary` | Phase is `awaiting_summary_yes` or `awaiting_amend_yes` |
| `confirm_price` | Phase is `quoted` or `quoted_amendment` |
| `cancel_request` | They said no |

`confirm_summary` calls Vaibhav's `check_refill(shop_code, slots, active_order_code)`.

`confirm_price` calls `commit_order(shop_code, quote_id, client_turn_id)`.

Same `client_turn_id` sent twice must return the same order, not a second one. You generate that id in the browser, one per finger-up.

Allowed days are 1, 2, and 4. Map `kal`, `tomorrow`, `naalai`, and `naalaikku` to 1 in Python as well as in the prompt. Units are `kg`, `l`, and `pc`.

Shop payload you are allowed to show and speak. Vendor cost is never in this JSON.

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

Speak `money.total`, the term, and `payment.due_date`. Do not read every tax line aloud. The large text on the phone can show the total and the due date. The tax split is for the laptop later. Vaibhav draws that on the manager page.

Blocked:

```json
{
  "ok": false,
  "reason": "credit_limit",
  "say": { "balance": 19500, "limit": 20000, "currency": "INR" }
}
```

Other `reason` values he can return: `missing_product`, `cannot_deliver`, `needs_manager`, `not_enough_to_amend`. On `needs_manager` you say the date cannot be confirmed yet. You do not say the vendor price. The shop page polls `GET /v1/sessions/current` every 2 seconds until the phase leaves `needs_manager`.

Commit result you speak:

```json
{
  "ok": true,
  "order_code": "ORD-1025",
  "version": 1,
  "action": "insert",
  "total": 945,
  "due_date": "2026-12-19",
  "term_code": "NET14"
}
```

An amendment returns `"action": "update"`, `"version": 2`, the same `order_code`, plus `previous_total` and `difference`.

While `BOOKS_MODE=mock`, `turns.py` returns the Anna Nagar rice quote above for any confirmed 10 kg rice summary, and the 20 kg update numbers from the plan (total 1785, difference 840, same term, same due date) when `active_order_code` is set. That mock is yours, in `turns.py`, so you can demo the two yeses before his SQL exists. Delete the mock path only after his PR is on `main` and a real turn works.

## Your build order

1. Shop page. One shop tap for Anna Nagar. After 30 idle minutes, one tap again. Huge Hold to talk button. Mic flags: echo cancellation, noise suppression, auto gain. WebM Opus. Ignore clips under 0.4 s. Cap 20 s.
2. `POST /v1/turns` with bearer token, audio, `client_turn_id`.
3. Gemini extracts slots. Same breath "10 kg… nahi, 20 kg" becomes one summary for 20 kg. A horn that hides the day asks only "1, 2, or 4?" No books call yet.
4. Read the summary. Wait for a clear yes. An unclear clip asks them to say confirm again and does not change phase.
5. On that yes, call `check_refill`. Speak total, term, and due date.
6. On the price yes, call `commit_order`. Speak the order code.
7. If an order is already placed and they change the quantity, ask "Change ORD-1025 from 10 kg to 20 kg?" That yes calls `check_refill` again. The next yes calls `commit_order` and you speak version 2 and the difference.
8. Phone on the same Wi-Fi as the laptop. Large text even if the phone has no Hindi or Tamil voice.

Reply in the language of the clip. Temperature low. Thinking off. At most 4 tool rounds. The prompt says: never say a rupee amount that was not in the latest tool result.

## Done when

- A noisy correction before the first yes does not call `check_refill`.
- Anna Nagar mock: total 945, 14 days, due 19 Dec 2026, order ORD-1025.
- Second yes on the same `client_turn_id` returns the same order code.
- "20 kg" after it is placed updates ORD-1025, it does not create ORD-1026.
- An unclear yes leaves the phase where it was.

## How we combine

You merge the voice PR first if the mock demo works. He merges the books PR when rice, the credit block, COD discount, and the 10 to 20 update pass his SQL tests. Then you set `BOOKS_MODE=db` on your branch, point `check_refill` and `commit_order` at his modules, and you run one real clip together. If his function names or JSON fields differ from this file, his file is wrong until he matches this contract, or you both change the contract in the same commit.
