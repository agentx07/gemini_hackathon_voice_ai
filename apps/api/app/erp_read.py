"""ERP reads. The mock answers today. Vaibhav points this at Postgres when BOOKS_MODE=db."""

from .config import settings


def books() -> dict:
    if settings.books_mode == "db":
        raise NotImplementedError("Vaibhav: read fact_order, fact_journal, and fact_order_event from Postgres.")
    from . import books_mock

    accounts = _accounts(books_mock.JOURNAL)
    orders = []
    for order in books_mock.ORDERS.values():
        orders.append(_order_row(order))
    orders.sort(key=lambda row: row["order_code"])
    return {
        "accounts": accounts,
        "orders": orders,
        "journal": list(books_mock.JOURNAL),
        "events": list(books_mock.EVENTS),
    }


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
