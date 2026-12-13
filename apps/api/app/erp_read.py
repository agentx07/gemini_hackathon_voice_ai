"""ERP reads. The mock answers today. Vaibhav points this at Postgres when BOOKS_MODE=db."""

from .config import settings


def warehouse_name() -> str:
    if settings.books_mode == "db":
        try:
            from .db import connect

            with connect() as conn:
                cur = conn.cursor()
                cur.execute("select warehouse_name from dim_warehouse order by warehouse_key limit 1")
                row = cur.fetchone()
                if row and row["warehouse_name"]:
                    return row["warehouse_name"]
        except Exception:
            return "Mandi House"
    return "Mandi House"


def shop_history(shop_code: str) -> dict:
    """Orders already written for this shop. An unconfirmed refill is not on the list."""
    from . import chat

    if settings.books_mode == "db":
        orders = _history_db(shop_code)
    else:
        orders = _history_mock(shop_code)
    spoken = chat.for_shop(shop_code)
    for row in orders:
        row["chat"] = spoken.get(row["order_code"], [])
    return {"orders": orders, "chat_days": chat.KEEP_DAYS}


def _history_mock(shop_code: str) -> list:
    from . import books_mock

    orders = []
    for order in books_mock.ORDERS.values():
        if order.get("shop_code") != shop_code:
            continue
        slots = order.get("slots") or {}
        raw = slots.get("lines") or []
        if raw:
            lines = [
                {"product": item.get("product_text") or item.get("product") or "", "qty": item.get("qty"), "unit": item.get("unit") or ""}
                for item in raw
            ]
        else:
            lines = [{"product": order.get("product_name") or "", "qty": order.get("qty"), "unit": order.get("unit") or ""}]
        orders.append(
            {
                "order_code": order["order_code"],
                "status": order.get("status"),
                "version": order.get("version"),
                "total": order.get("total"),
                "due_date": order.get("due_date"),
                "term_code": order.get("term_code"),
                "lines": lines,
            }
        )
    orders.sort(key=lambda row: row["order_code"], reverse=True)
    return orders


def _history_db(shop_code: str) -> list:
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            select o.order_code, o.status, o.version, t.code as term_code, d.full_date as due_date,
                   p.product_name, l.qty, p.unit, l.line_total
            from fact_order o
            join dim_shop s on s.shop_key = o.shop_key
            join dim_payment_term t on t.term_key = o.term_key
            join dim_date d on d.date_key = o.due_date_key
            join fact_order_line l on l.order_code = o.order_code
            join dim_product p on p.product_key = l.product_key
            where s.shop_code = %s
            order by o.order_code desc, p.product_name
            """,
            (shop_code,),
        )
        grouped: dict[str, dict] = {}
        for row in cur.fetchall():
            item = grouped.get(row["order_code"])
            if item is None:
                item = {
                    "order_code": row["order_code"],
                    "status": row["status"],
                    "version": row["version"],
                    "total": 0.0,
                    "due_date": row["due_date"].isoformat(),
                    "term_code": row["term_code"],
                    "lines": [],
                }
                grouped[row["order_code"]] = item
            item["lines"].append(
                {"product": row["product_name"], "qty": float(row["qty"]), "unit": row["unit"]}
            )
            item["total"] = round(item["total"] + float(row["line_total"]), 2)
        return list(grouped.values())


def books() -> dict:
    if settings.books_mode == "db":
        payload = _books_db()
    else:
        from . import books_mock

        accounts = _accounts(books_mock.JOURNAL)
        orders = []
        for order in books_mock.ORDERS.values():
            orders.append(_order_row(order))
        orders.sort(key=lambda row: row["order_code"])
        payload = {
            "accounts": accounts,
            "orders": orders,
            "journal": list(books_mock.JOURNAL),
            "events": list(books_mock.EVENTS),
        }
    payload["warehouse_name"] = warehouse_name()
    return payload


def _books_db() -> dict:
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            select j.journal_id, j.line_no, a.code as account_code, a.account_name,
                   s.shop_code, s.shop_name, j.order_code, j.debit, j.credit, j.memo
            from fact_journal j
            join dim_account a on a.account_key = j.account_key
            left join dim_shop s on s.shop_key = j.shop_key
            order by j.journal_line_id
            """
        )
        journal = [
            {**row, "debit": float(row["debit"]), "credit": float(row["credit"])} for row in cur.fetchall()
        ]
        cur.execute(
            """
            select o.order_code, s.shop_code, s.shop_name, p.product_name, l.qty, p.unit,
                   o.sla_days as days, o.status, o.version, t.code as term_code,
                   d.full_date as due_date, l.unit_price_ex_gst, l.discount, l.delivery_ex_gst,
                   l.cgst, l.sgst, l.line_total
            from fact_order o
            join dim_shop s on s.shop_key = o.shop_key
            join dim_payment_term t on t.term_key = o.term_key
            join dim_date d on d.date_key = o.due_date_key
            join fact_order_line l on l.order_code = o.order_code
            join dim_product p on p.product_key = l.product_key
            order by o.order_code
            """
        )
        orders = []
        for row in cur.fetchall():
            goods = float(row["unit_price_ex_gst"]) * float(row["qty"])
            orders.append(
                _order_row(
                    {
                        "order_code": row["order_code"],
                        "shop_code": row["shop_code"],
                        "shop_name": row["shop_name"],
                        "product_name": row["product_name"],
                        "qty": float(row["qty"]),
                        "unit": row["unit"],
                        "days": row["days"],
                        "status": row["status"],
                        "version": row["version"],
                        "term_code": row["term_code"],
                        "due_date": row["due_date"].isoformat(),
                        "total": float(row["line_total"]),
                        "money": {
                            "goods_ex_gst": round(goods, 2),
                            "discount": float(row["discount"]),
                            "delivery_ex_gst": float(row["delivery_ex_gst"]),
                            "cgst": float(row["cgst"]),
                            "sgst": float(row["sgst"]),
                        },
                    }
                )
            )
        cur.execute(
            "select order_code, version, event_type, before_state, after_state "
            "from fact_order_event order by event_id"
        )
        events = [
            {
                "order_code": row["order_code"],
                "version": row["version"],
                "event_type": row["event_type"],
                "before_total": (row["before_state"] or {}).get("total"),
                "after_total": (row["after_state"] or {}).get("total"),
            }
            for row in cur.fetchall()
        ]
    return {"accounts": _accounts(journal), "orders": orders, "journal": journal, "events": events}


def _order_row(order: dict) -> dict:
    money = order["money"]
    return {
        "order_code": order["order_code"],
        "shop_code": order["shop_code"],
        "shop_name": order["shop_name"],
        "product_name": order["product_name"],
        "qty": order["qty"],
        "unit": order["unit"],
        "days": order["days"],
        "status": order["status"],
        "version": order["version"],
        "term_code": order["term_code"],
        "due_date": order["due_date"],
        "total": order["total"],
        "goods_ex_gst": money["goods_ex_gst"],
        "discount": money["discount"],
        "delivery_ex_gst": money["delivery_ex_gst"],
        "cgst": money["cgst"],
        "sgst": money["sgst"],
    }


def _accounts(journal: list[dict]) -> list[dict]:
    catalog = [
        ("CASH", "Cash", "asset"),
        ("AR", "Accounts receivable", "asset"),
        ("INV", "Inventory", "asset"),
        ("SALES", "Sales", "income"),
        ("DISC", "Sales discount", "income"),
        ("DELIVERY", "Delivery income", "income"),
        ("CGST", "CGST payable", "liability"),
        ("SGST", "SGST payable", "liability"),
        ("COGS", "COGS", "expense"),
    ]
    debit = {code: 0.0 for code, _, _ in catalog}
    credit = {code: 0.0 for code, _, _ in catalog}
    for line in journal:
        debit[line["account_code"]] = round(debit.get(line["account_code"], 0) + line["debit"], 2)
        credit[line["account_code"]] = round(credit.get(line["account_code"], 0) + line["credit"], 2)
    rows = []
    for code, name, kind in catalog:
        if kind in ("asset", "expense"):
            balance = round(debit[code] - credit[code], 2)
        else:
            balance = round(credit[code] - debit[code], 2)
        rows.append(
            {
                "account_code": code,
                "account_name": name,
                "kind": kind,
                "debit": debit[code],
                "credit": credit[code],
                "balance": balance,
            }
        )
    return rows
