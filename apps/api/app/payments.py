"""Vaibhav's cash and delivery writes. Manager buttons, not the voice path.

record_payment: append fact_payment, post Dr Cash, Cr Accounts receivable.
mark_delivered: issue the reserved stock and close the order.
"""

from datetime import date
from decimal import Decimal

from .config import settings
from .db import WAREHOUSE_KEY, connect
from .orders import _post


def _key(day: date) -> int:
    return int(day.strftime("%Y%m%d"))


def _open_balance(cur, order_code: str) -> Decimal:
    cur.execute(
        """
        select coalesce(sum(j.debit - j.credit), 0) as bal from fact_journal j
        join dim_account a on a.account_key = j.account_key
        where a.code = 'AR' and j.order_code = %s
        """,
        (order_code,),
    )
    return Decimal(cur.fetchone()["bal"])


def record_payment(order_code: str, amount: float, method: str) -> dict:
    if settings.books_mode != "db":
        raise NotImplementedError("Vaibhav: record_payment needs BOOKS_MODE=db.")
    amount = Decimal(str(amount))
    if amount <= 0:
        raise ValueError("amount must be positive")
    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            "select order_code, shop_key, status from fact_order where order_code = %s for update",
            (order_code,),
        )
        order = cur.fetchone()
        if order is None:
            raise ValueError(f"unknown order {order_code}")
        if order["status"] not in ("placed", "awaiting_payment"):
            raise ValueError(f"order is {order['status']}, cannot take payment")
        open_before = _open_balance(cur, order_code)
        if amount > open_before:
            raise ValueError(f"amount exceeds open balance {open_before}")

        today = _key(date.today())
        cur.execute(
            "insert into fact_payment (order_code, shop_key, date_key, amount, method) values (%s, %s, %s, %s, %s)",
            (order_code, order["shop_key"], today, amount, method),
        )
        _post(cur, today, order["shop_key"], order_code, "Payment", [("CASH", amount), ("AR", -amount)])

        remaining = open_before - amount
        if order["status"] == "awaiting_payment" and remaining == 0:
            cur.execute("update fact_order set status = 'placed' where order_code = %s", (order_code,))
        return {"ok": True, "order_code": order_code, "paid": float(amount), "open_balance": float(remaining)}


def mark_delivered(order_code: str) -> dict:
    if settings.books_mode != "db":
        raise NotImplementedError("Vaibhav: mark_delivered needs BOOKS_MODE=db.")
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("select order_code, status from fact_order where order_code = %s for update", (order_code,))
        order = cur.fetchone()
        if order is None:
            raise ValueError(f"unknown order {order_code}")
        if order["status"] != "placed":
            raise ValueError(f"order is {order['status']}, cannot deliver")

        today = _key(date.today())
        cur.execute("select product_key, qty from fact_order_line where order_code = %s", (order_code,))
        for line in cur.fetchall():
            qty = Decimal(line["qty"])
            cur.execute(
                "update inventory_balance set on_hand = on_hand - %s, reserved = reserved - %s "
                "where product_key = %s and warehouse_key = %s",
                (qty, qty, line["product_key"], WAREHOUSE_KEY),
            )
            cur.execute(
                "insert into fact_stock_movement (product_key, warehouse_key, order_code, date_key, qty, movement) "
                "values (%s, %s, %s, %s, %s, 'issue')",
                (line["product_key"], WAREHOUSE_KEY, order_code, today, qty),
            )
        cur.execute("update fact_order set status = 'closed' where order_code = %s", (order_code,))
        cur.execute(
            "insert into fact_order_event (order_code, version, event_type, before_state, after_state) "
            "select order_code, version, 'delivered', NULL, '{\"status\": \"closed\"}'::jsonb "
            "from fact_order where order_code = %s",
            (order_code,),
        )
        return {"ok": True, "order_code": order_code, "status": "closed", "open_balance": float(_open_balance(cur, order_code))}
