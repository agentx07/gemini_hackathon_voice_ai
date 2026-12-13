"""Vaibhav's books, against Postgres. Plain functions, no audio.

Run on a FRESH database, because stock and balances change as the tests run:
  docker compose down -v; docker compose up -d
  Get-Content apps\api\sql\schema.sql -Raw | docker compose exec -T postgres psql -U refill -d refill
  Get-Content apps\api\sql\seed.sql -Raw | docker compose exec -T postgres psql -U refill -d refill
  $env:BOOKS_MODE='db'; .\\.venv\\Scripts\\python.exe apps\\api\\test_books_db.py
"""

import os
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
os.environ.setdefault("BOOKS_MODE", "db")

from app.config import settings  # noqa: E402
from app.contract import Slots  # noqa: E402
from app.db import connect  # noqa: E402
from app.erp_read import books  # noqa: E402
from app.fulfillment import check_refill  # noqa: E402
from app.orders import cancel_open, commit_order  # noqa: E402
from app.payments import mark_delivered, record_payment  # noqa: E402

CONFIRM = date(2026, 12, 5)
assert settings.books_mode == "db", "set BOOKS_MODE=db before running"


def rice(qty: float = 10, days: int = 1) -> Slots:
    return Slots(product_text="rice", qty=qty, unit="kg", days=days)


def scalar(sql: str, params: tuple = ()):
    with connect() as conn:
        return conn.execute(sql, params).fetchone()


def test_t_nagar_cod_quote():
    result = check_refill("t-nagar", rice(), None, CONFIRM)
    assert result.ok and result.phase == "quoted", result
    assert result.money.total == 928.20
    assert result.money.discount == 16.0
    assert result.payment.term_code == "COD" and result.payment.due_date == "2026-12-05"


def test_net14_quote_under_limit():
    result = check_refill("kilpauk", rice(), None, CONFIRM)
    assert result.ok, result
    assert result.money.total == 945.0
    assert result.money.cgst == 22.5 and result.money.sgst == 22.5
    assert result.payment.term_code == "NET14" and result.payment.due_date == "2026-12-19"


def test_anna_nagar_is_blocked():
    result = check_refill("anna-nagar", rice(), None, CONFIRM)
    assert not result.ok and result.reason == "credit_limit"
    assert result.say == {"balance": 19500.0, "limit": 20000.0, "currency": "INR"}
    assert result.money is None


def test_commit_is_idempotent():
    quote = check_refill("kilpauk", rice(), None, CONFIRM)
    first = commit_order("kilpauk", quote.quote_id, "test-turn-1")
    again = commit_order("kilpauk", quote.quote_id, "test-turn-1")
    assert first.ok and first.action == "insert" and first.version == 1
    assert again.order_code == first.order_code
    count = scalar("select count(*) as n from fact_order where order_code = %s", (first.order_code,))["n"]
    assert count == 1
    global ORDER
    ORDER = first.order_code


def test_amend_to_20kg_same_order():
    quote = check_refill("kilpauk", rice(20), ORDER, CONFIRM)
    assert quote.ok and quote.phase == "quoted_amendment", quote
    assert quote.money.total == 1785.0
    assert quote.payment.term_code == "NET14" and quote.payment.due_date == "2026-12-19"
    updated = commit_order("kilpauk", quote.quote_id, "test-turn-2")
    assert updated.action == "update" and updated.version == 2 and updated.order_code == ORDER
    assert updated.difference == 840.0
    assert updated.term_code == "NET14" and updated.due_date == "2026-12-19"
    diff = scalar(
        """
        select sum(j.debit) as d from fact_journal j
        join dim_account a on a.account_key = j.account_key
        where j.order_code = %s and a.code = 'AR' and j.memo = 'Amendment'
        """,
        (ORDER,),
    )["d"]
    assert Decimal(diff) == Decimal("840.00")


def test_amend_with_no_stock_changes_nothing():
    # COD shop: no credit check in the way, so the stock check is what refuses.
    quote = check_refill("t-nagar", rice(10), None, CONFIRM)
    placed = commit_order("t-nagar", quote.quote_id, "test-turn-4")
    short = check_refill("t-nagar", rice(501), placed.order_code, CONFIRM)
    assert not short.ok and short.reason == "not_enough_to_amend", short
    row = scalar("select version from fact_order where order_code = %s", (placed.order_code,))
    assert row["version"] == 1


def test_soap_uses_vendor_path_within_budget():
    quote = check_refill("kilpauk", Slots(product_text="soap", qty=5, unit="pc", days=2), None, CONFIRM)
    assert quote.ok and quote.phase == "quoted", quote
    row = scalar("select source, vendor_key from quote where quote_id = %s", (quote.quote_id,))
    assert row["source"] == "vendor" and row["vendor_key"] == 1


def test_over_budget_goes_to_manager():
    with connect() as conn:
        conn.execute("update budgets set max_landed_cost_per_unit = 10 where product_key = 4")
    soap = Slots(product_text="soap", qty=5, unit="pc", days=2)
    result = check_refill("kilpauk", soap, None, CONFIRM)
    assert result.phase == "needs_manager" and result.reason == "needs_manager"
    assert result.money is None
    again = check_refill("kilpauk", soap, None, CONFIRM)
    assert again.phase == "needs_manager"
    reviews = scalar("select count(*) as n from fact_manager_review where decision is null")["n"]
    assert reviews == 1
    with connect() as conn:
        conn.execute("update budgets set max_landed_cost_per_unit = 18 where product_key = 4")


def test_payment_then_delivered():
    paid = record_payment(ORDER, 1785.0, "upi")
    assert paid["open_balance"] == 0.0
    closed = mark_delivered(ORDER)
    assert closed["status"] == "closed"
    stock = scalar("select on_hand, reserved from inventory_balance where product_key = 1")
    # 500 - 20 delivered = 480. The open T Nagar order (10 kg) still holds its reservation.
    assert Decimal(stock["on_hand"]) == Decimal("480") and Decimal(stock["reserved"]) == Decimal("10")


def test_cancel_releases_and_reverses():
    quote = check_refill("t-nagar", rice(2), None, CONFIRM)
    placed = commit_order("t-nagar", quote.quote_id, "test-turn-3")
    cancelled = cancel_open("t-nagar", placed.order_code)
    assert cancelled.action == "cancel"
    status = scalar("select status from fact_order where order_code = %s", (placed.order_code,))["status"]
    assert status == "cancelled"
    balance = scalar(
        """
        select coalesce(sum(j.debit - j.credit), 0) as bal from fact_journal j
        join dim_account a on a.account_key = j.account_key
        where a.code = 'AR' and j.order_code = %s
        """,
        (placed.order_code,),
    )["bal"]
    assert Decimal(balance) == 0


def test_erp_shape_matches_screens():
    body = books()
    assert set(body) == {"accounts", "orders", "journal", "events", "warehouse_name"}
    order = next(row for row in body["orders"] if row["order_code"] == ORDER)
    assert order["version"] == 2 and order["term_code"] == "NET14"
    history = [event["event_type"] for event in body["events"] if event["order_code"] == ORDER]
    assert history == ["created", "amended", "delivered"], history


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
            except AssertionError as failure:
                print("FAIL", name, failure)
                raise
            print("ok", name)
    print("books db ok", date.today().isoformat())
