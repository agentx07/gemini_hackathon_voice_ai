"""Vaibhav's order write. One transaction per commit: order, event, journal, reservation, turn log.

The quote saved by check_refill is the only thing posted. The same client_turn_id returns the
stored result and never inserts a second order.
"""

import logging
from datetime import date
from decimal import Decimal

from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout

from .config import settings
from .contract import OrderResult
from .db import WAREHOUSE_KEY, connect, money
from .logging_config import log_event

logger = logging.getLogger("app.orders")


def _key(day: date) -> int:
    return int(day.strftime("%Y%m%d"))


def _date_str(cur, date_key: int) -> str:
    cur.execute("select full_date from dim_date where date_key = %s", (date_key,))
    return cur.fetchone()["full_date"].isoformat()


def _post(cur, date_key: int, shop_key: int, order_code: str | None, memo: str, lines: list[tuple[str, Decimal]]) -> None:
    """Each line is (account code, signed amount). Positive is debit, negative is credit."""
    cur.execute("select 'J-' || nextval('journal_seq') as jid")
    journal_id = cur.fetchone()["jid"]
    cur.execute("select code, account_key from dim_account")
    keys = {row["code"]: row["account_key"] for row in cur.fetchall()}
    number = 0
    for code, amount in lines:
        if amount == 0:
            continue
        number += 1
        debit, credit = (amount, Decimal(0)) if amount > 0 else (Decimal(0), -amount)
        cur.execute(
            """
            insert into fact_journal (journal_id, line_no, date_key, account_key, shop_key, order_code, debit, credit, memo)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (journal_id, number, date_key, keys[code], shop_key, order_code, debit, credit, memo),
        )


def _stock_free(cur, product_key: int) -> Decimal:
    cur.execute(
        "select on_hand, reserved from inventory_balance where product_key = %s and warehouse_key = %s for update",
        (product_key, WAREHOUSE_KEY),
    )
    stock = cur.fetchone()
    return Decimal(stock["on_hand"]) - Decimal(stock["reserved"])


def _reserve(cur, product_key: int, order_code: str, qty: Decimal, today: int) -> None:
    """Positive qty reserves more. Negative qty releases stock back."""
    cur.execute(
        "update inventory_balance set reserved = reserved + %s where product_key = %s and warehouse_key = %s",
        (qty, product_key, WAREHOUSE_KEY),
    )
    cur.execute(
        """
        insert into fact_stock_movement (product_key, warehouse_key, order_code, date_key, qty, movement)
        values (%s, %s, %s, %s, %s, %s)
        """,
        (product_key, WAREHOUSE_KEY, order_code, today, abs(qty), "reserve" if qty > 0 else "release"),
    )


def _quote_lines(q: dict) -> list[dict]:
    raw = q.get("lines")
    if isinstance(raw, list) and raw:
        return list(raw)
    return [{
        "product_key": q["product_key"],
        "qty": q["qty"],
        "unit_price_ex_gst": None,
        "discount": q["discount"],
        "delivery_ex_gst": q["delivery_ex_gst"],
        "cgst": q["cgst"],
        "sgst": q["sgst"],
        "line_total": q["total"],
    }]


def _line_money(row: dict, key: str) -> Decimal:
    return Decimal(str(row[key]))


def _write_line(cur, order_code: str, row: dict, unit_price) -> None:
    cur.execute(
        """
        insert into fact_order_line (order_code, product_key, qty, unit_price_ex_gst, discount,
          delivery_ex_gst, cgst, sgst, line_total)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            order_code, int(row["product_key"]), _line_money(row, "qty"), unit_price,
            _line_money(row, "discount"), _line_money(row, "delivery_ex_gst"),
            _line_money(row, "cgst"), _line_money(row, "sgst"), _line_money(row, "line_total"),
        ),
    )


def _insert_order(cur, q: dict) -> OrderResult:
    lines = _quote_lines(q)
    cur.execute("select code, kind from dim_payment_term where term_key = %s", (q["term_key"],))
    term = cur.fetchone()
    costs: dict[int, Decimal] = {}
    for row in lines:
        product_key = int(row["product_key"])
        cur.execute(
            "select price_ex_gst, cost_ex_gst from dim_product where product_key = %s",
            (product_key,),
        )
        product = cur.fetchone()
        costs[product_key] = Decimal(product["cost_ex_gst"])
        if row.get("unit_price_ex_gst") in (None, ""):
            row["unit_price_ex_gst"] = product["price_ex_gst"]
        if _stock_free(cur, product_key) < _line_money(row, "qty"):
            return OrderResult(ok=False, reason="cannot_deliver")

    cur.execute("select nextval('order_code_seq') as n")
    code = f"ORD-{cur.fetchone()['n']}"
    today = _key(date.today())
    status = "awaiting_payment" if term["kind"] == "advance" else "placed"
    cur.execute(
        """
        insert into fact_order (order_code, shop_key, term_key, order_date_key, due_date_key,
          delivery_date_key, sla_days, status, version, source, vendor_key)
        values (%s, %s, %s, %s, %s, %s, %s, %s, 1, 'warehouse', NULL)
        """,
        (code, q["shop_key"], q["term_key"], today, q["due_date_key"], q["delivery_date_key"], q["days"], status),
    )
    qty = Decimal(0)
    cogs = Decimal(0)
    for row in lines:
        product_key = int(row["product_key"])
        line_qty = _line_money(row, "qty")
        qty += line_qty
        cogs += money(costs[product_key] * line_qty)
        _write_line(cur, code, row, _line_money(row, "unit_price_ex_gst"))
        _reserve(cur, product_key, code, line_qty, today)
    snapshot = {"qty": float(qty), "lines": len(lines), "total": float(q["total"]), "status": status, "version": 1}
    cur.execute(
        "insert into fact_order_event (order_code, version, event_type, before_state, after_state) "
        "values (%s, 1, 'created', NULL, %s)",
        (code, Jsonb(snapshot)),
    )

    goods = Decimal(q["goods_ex_gst"])
    _post(
        cur,
        today,
        q["shop_key"],
        code,
        "Invoice",
        [
            ("AR", Decimal(q["total"])),
            ("DISC", Decimal(q["discount"])),
            ("SALES", -goods),
            ("DELIVERY", -Decimal(q["delivery_ex_gst"])),
            ("CGST", -Decimal(q["cgst"])),
            ("SGST", -Decimal(q["sgst"])),
            ("COGS", cogs),
            ("INV", -cogs),
        ],
    )
    return OrderResult(
        ok=True,
        order_code=code,
        version=1,
        action="insert",
        total=float(q["total"]),
        due_date=_date_str(cur, q["due_date_key"]),
        term_code=term["code"],
    )


def _amend_order(cur, q: dict) -> OrderResult:
    code = q["order_code"]
    cur.execute(
        "select order_code, shop_key, term_key, due_date_key, status, version from fact_order "
        "where order_code = %s for update",
        (code,),
    )
    order = cur.fetchone()
    # Stale quote: the order moved on since check_refill ran. Nothing is written.
    if order is None or order["status"] != "placed" or order["version"] != q["base_version"]:
        return OrderResult(ok=False, reason="cannot_deliver")

    cur.execute(
        """
        select product_key, qty, unit_price_ex_gst, discount, delivery_ex_gst, cgst, sgst, line_total
        from fact_order_line where order_code = %s for update
        """,
        (code,),
    )
    old_rows = cur.fetchall()
    if not old_rows:
        return OrderResult(ok=False, reason="cannot_deliver")
    new_lines = _quote_lines(q)
    old = {int(row["product_key"]): row for row in old_rows}
    fresh = {int(row["product_key"]): row for row in new_lines}
    costs: dict[int, Decimal] = {}
    deltas: dict[int, Decimal] = {}
    today = _key(date.today())
    for product_key in set(old) | set(fresh):
        cur.execute("select price_ex_gst, cost_ex_gst from dim_product where product_key = %s", (product_key,))
        product = cur.fetchone()
        costs[product_key] = Decimal(product["cost_ex_gst"])
        row = fresh.get(product_key)
        if row is not None and row.get("unit_price_ex_gst") in (None, ""):
            row["unit_price_ex_gst"] = product["price_ex_gst"]
        old_qty = Decimal(old[product_key]["qty"]) if product_key in old else Decimal(0)
        new_qty = _line_money(row, "qty") if row is not None else Decimal(0)
        delta = new_qty - old_qty
        deltas[product_key] = delta
        if delta > 0 and _stock_free(cur, product_key) < delta:
            return OrderResult(ok=False, reason="not_enough_to_amend")

    old_goods = money(sum((Decimal(row["unit_price_ex_gst"]) * Decimal(row["qty"]) for row in old_rows), Decimal(0)))
    old_total = sum((Decimal(row["line_total"]) for row in old_rows), Decimal(0))
    old_discount = sum((Decimal(row["discount"]) for row in old_rows), Decimal(0))
    old_delivery = sum((Decimal(row["delivery_ex_gst"]) for row in old_rows), Decimal(0))
    old_cgst = sum((Decimal(row["cgst"]) for row in old_rows), Decimal(0))
    old_sgst = sum((Decimal(row["sgst"]) for row in old_rows), Decimal(0))
    new_version = order["version"] + 1
    before = {"lines": len(old_rows), "total": float(old_total), "version": order["version"]}
    after = {"lines": len(fresh), "total": float(q["total"]), "version": new_version}

    cur.execute(
        "update fact_order set version = %s, delivery_date_key = %s, sla_days = %s where order_code = %s",
        (new_version, q["delivery_date_key"], q["days"], code),
    )
    for product_key, row in fresh.items():
        if product_key in old:
            cur.execute(
                """
                update fact_order_line set qty = %s, unit_price_ex_gst = %s, discount = %s,
                  delivery_ex_gst = %s, cgst = %s, sgst = %s, line_total = %s
                where order_code = %s and product_key = %s
                """,
                (
                    _line_money(row, "qty"), _line_money(row, "unit_price_ex_gst"), _line_money(row, "discount"),
                    _line_money(row, "delivery_ex_gst"), _line_money(row, "cgst"), _line_money(row, "sgst"),
                    _line_money(row, "line_total"), code, product_key,
                ),
            )
        else:
            _write_line(cur, code, row, _line_money(row, "unit_price_ex_gst"))
    for product_key in old:
        if product_key not in fresh:
            cur.execute(
                "delete from fact_order_line where order_code = %s and product_key = %s",
                (code, product_key),
            )
    for product_key, delta in deltas.items():
        if delta != 0:
            _reserve(cur, product_key, code, delta, today)
    cur.execute(
        "insert into fact_order_event (order_code, version, event_type, before_state, after_state) "
        "values (%s, %s, 'amended', %s, %s)",
        (code, new_version, Jsonb(before), Jsonb(after)),
    )

    # Journal the difference only.
    d_goods = Decimal(q["goods_ex_gst"]) - old_goods
    d_disc = Decimal(q["discount"]) - old_discount
    d_total = Decimal(q["total"]) - old_total
    d_cgst = Decimal(q["cgst"]) - old_cgst
    d_sgst = Decimal(q["sgst"]) - old_sgst
    d_delivery = Decimal(q["delivery_ex_gst"]) - old_delivery
    d_cogs = sum((money(costs[product_key] * delta) for product_key, delta in deltas.items()), Decimal(0))
    _post(
        cur,
        today,
        order["shop_key"],
        code,
        "Amendment",
        [
            ("AR", d_total),
            ("DISC", d_disc),
            ("SALES", -d_goods),
            ("DELIVERY", -d_delivery),
            ("CGST", -d_cgst),
            ("SGST", -d_sgst),
            ("COGS", d_cogs),
            ("INV", -d_cogs),
        ],
    )
    return OrderResult(
        ok=True,
        order_code=code,
        version=new_version,
        action="update",
        total=float(q["total"]),
        previous_total=float(old_total),
        difference=float(d_total),
        due_date=_date_str(cur, order["due_date_key"]),
        term_code=_term_code(cur, order["term_key"]),
    )


def _term_code(cur, term_key: int) -> str:
    cur.execute("select code from dim_payment_term where term_key = %s", (term_key,))
    return cur.fetchone()["code"]


def _still_allowed(cur, q: dict) -> OrderResult | None:
    """Credit and delivery capacity, under row locks, in the same transaction as the write."""
    cur.execute(
        "select zone, credit_limit from dim_shop where shop_key = %s for update",
        (q["shop_key"],),
    )
    shop = cur.fetchone()
    cur.execute("select kind from dim_payment_term where term_key = %s", (q["term_key"],))
    kind = cur.fetchone()["kind"]
    if kind == "credit":
        cur.execute(
            """
            select coalesce(sum(j.debit - j.credit), 0) as bal
            from fact_journal j join dim_account a on a.account_key = j.account_key
            where a.code = 'AR' and j.shop_key = %s
              and (%s::text is null or j.order_code is distinct from %s::text)
            """,
            (q["shop_key"], q["order_code"], q["order_code"]),
        )
        balance = Decimal(cur.fetchone()["bal"])
        if balance + Decimal(q["total"]) > Decimal(shop["credit_limit"]):
            return OrderResult(ok=False, reason="credit_limit")
    cur.execute(
        "select capacity_per_day from delivery_rules where zone = %s and sla_days = %s for update",
        (shop["zone"], q["days"]),
    )
    rule = cur.fetchone()
    if rule is None:
        return OrderResult(ok=False, reason="cannot_deliver")
    cur.execute(
        """
        select count(*) as n from fact_order o
        join dim_shop s on s.shop_key = o.shop_key
        where s.zone = %s and o.delivery_date_key = %s
          and o.status in ('placed', 'awaiting_payment')
          and (%s::text is null or o.order_code is distinct from %s::text)
        """,
        (shop["zone"], q["delivery_date_key"], q["order_code"], q["order_code"]),
    )
    if cur.fetchone()["n"] >= rule["capacity_per_day"]:
        return OrderResult(ok=False, reason="cannot_deliver")
    return None


def _commit_db(shop_code: str, quote_id: str, client_turn_id: str) -> OrderResult:
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("select result from turn_log where client_turn_id = %s", (client_turn_id,))
        seen = cur.fetchone()
        if seen is not None:
            return OrderResult.model_validate(seen["result"])

        cur.execute("select * from quote where quote_id = %s for update", (quote_id,))
        q = cur.fetchone()
        if q is None:
            return OrderResult(ok=False, reason="missing_slot")
        if q.get("consumed_at") is not None:
            return OrderResult(ok=False, reason="cannot_deliver")
        cur.execute("select shop_code from dim_shop where shop_key = %s", (q["shop_key"],))
        if cur.fetchone()["shop_code"] != shop_code:
            return OrderResult(ok=False, reason="missing_slot")
        if q["source"] == "vendor":
            raise NotImplementedError("Vaibhav: vendor-sourced orders are quoted but not posted yet.")

        blocked = _still_allowed(cur, q)
        if blocked is not None:
            return blocked
        result = _amend_order(cur, q) if q["order_code"] else _insert_order(cur, q)
        if result.ok:
            cur.execute("update quote set consumed_at = now() where quote_id = %s", (quote_id,))
            cur.execute(
                "insert into turn_log (client_turn_id, order_code, result) values (%s, %s, %s)",
                (client_turn_id, result.order_code, Jsonb(result.model_dump())),
            )
        return result


def commit_order(shop_code: str, quote_id: str, client_turn_id: str) -> OrderResult:
    log_event(logger, "commit.start", shop_code=shop_code, quote_id=quote_id, client_turn_id=client_turn_id)
    if settings.books_mode != "db":
        from .books_mock import commit_order as mock_commit

        result = mock_commit(shop_code, quote_id, client_turn_id)
    else:
        try:
            result = _commit_db(shop_code, quote_id, client_turn_id)
        except PoolTimeout:
            log_event(logger, "commit.busy", shop_code=shop_code, quote_id=quote_id)
            return OrderResult(ok=False, reason="cannot_deliver")
    log_event(
        logger,
        "commit.done",
        ok=result.ok,
        action=result.action,
        order_code=result.order_code,
        version=result.version,
        total=result.total,
    )
    return result


def _cancel_db(shop_code: str, order_code: str) -> OrderResult:
    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            select o.order_code, o.shop_key, o.status from fact_order o
            join dim_shop s on s.shop_key = o.shop_key
            where o.order_code = %s and s.shop_code = %s for update of o
            """,
            (order_code, shop_code),
        )
        order = cur.fetchone()
        if order is None or order["status"] not in ("placed", "awaiting_payment"):
            if order is not None and order["status"] == "closed":
                return OrderResult(ok=False, order_code=order_code, reason="cannot_deliver")
            return OrderResult(ok=True, action="none")
        cur.execute("select 1 from fact_payment where order_code = %s limit 1", (order_code,))
        if cur.fetchone() is not None:
            return OrderResult(ok=False, order_code=order_code, reason="cannot_deliver")

        today = _key(date.today())
        cur.execute("select product_key, qty from fact_order_line where order_code = %s", (order_code,))
        for line in cur.fetchall():
            _reserve(cur, line["product_key"], order_code, -Decimal(line["qty"]), today)

        cur.execute(
            """
            select a.code, j.debit, j.credit from fact_journal j
            join dim_account a on a.account_key = j.account_key
            where j.order_code = %s order by j.journal_line_id
            """,
            (order_code,),
        )
        reversal = [(row["code"], Decimal(row["credit"]) - Decimal(row["debit"])) for row in cur.fetchall()]
        _post(cur, today, order["shop_key"], order_code, "Cancellation", reversal)

        cur.execute("update fact_order set status = 'cancelled' where order_code = %s", (order_code,))
        cur.execute(
            "insert into fact_order_event (order_code, version, event_type, before_state, after_state) "
            "select order_code, version, 'cancelled', NULL, '{\"status\": \"cancelled\"}'::jsonb "
            "from fact_order where order_code = %s",
            (order_code,),
        )
        return OrderResult(ok=True, order_code=order_code, action="cancel")


def cancel_open(shop_code: str, order_code: str | None) -> OrderResult:
    log_event(logger, "cancel.start", shop_code=shop_code, order_code=order_code)
    if settings.books_mode != "db":
        from .books_mock import cancel_open as mock_cancel

        return mock_cancel(order_code)
    if not order_code:
        return OrderResult(ok=True, action="none")
    return _cancel_db(shop_code, order_code)
