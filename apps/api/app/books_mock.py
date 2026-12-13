"""Stand-in books. Matches the seed rules until Vaibhav's SQL path is on.

Anna Nagar is NET14 and already owes 19500 against a 20000 limit.
T Nagar is cash on delivery with 2% off goods.
"""

import threading
from datetime import date, timedelta

from .contract import CheckResult, Money, OrderResult, Payment, Slots, Summary

SHOPS = {
    "anna-nagar": {
        "name": "Anna Nagar",
        "term_code": "NET14",
        "due_days": 14,
        "kind": "credit",
        "discount_pct": 0.0,
        "balance": 19500.0,
        "limit": 20000.0,
    },
    "t-nagar": {
        "name": "T Nagar",
        "term_code": "COD",
        "due_days": 0,
        "kind": "cod",
        "discount_pct": 0.02,
        "balance": 0.0,
        "limit": 5000.0,
    },
    "kilpauk": {
        "name": "Kilpauk",
        "term_code": "NET14",
        "due_days": 14,
        "kind": "credit",
        "discount_pct": 0.0,
        "balance": 0.0,
        "limit": 20000.0,
    },
    "adyar": {
        "name": "Adyar",
        "term_code": "NET14",
        "due_days": 14,
        "kind": "credit",
        "discount_pct": 0.0,
        "balance": 0.0,
        "limit": 20000.0,
    },
    "velachery": {
        "name": "Velachery",
        "term_code": "COD",
        "due_days": 0,
        "kind": "cod",
        "discount_pct": 0.02,
        "balance": 0.0,
        "limit": 5000.0,
    },
}

PRICES = {
    "rice": (80.0, "kg", "Rice"),
    "dal": (70.0, "kg", "Dal"),
    "oil": (200.0, "l", "Oil"),
    "soap": (20.0, "pc", "Soap"),
}

DELIVERY_EX_GST = 100.0
COSTS = {"rice": 60.0, "dal": 50.0, "oil": 150.0, "soap": 12.0}
QUOTES: dict[str, dict] = {}
ORDERS: dict[str, dict] = {}
EVENTS: list[dict] = []
JOURNAL: list[dict] = [
    {
        "journal_id": "J-OLD",
        "line_no": 1,
        "account_code": "AR",
        "account_name": "Accounts receivable",
        "shop_code": "anna-nagar",
        "shop_name": "Anna Nagar",
        "order_code": None,
        "debit": 19500.0,
        "credit": 0.0,
        "memo": "Opening unpaid invoice",
    },
    {
        "journal_id": "J-OLD",
        "line_no": 2,
        "account_code": "SALES",
        "account_name": "Sales",
        "shop_code": "anna-nagar",
        "shop_name": "Anna Nagar",
        "order_code": None,
        "debit": 0.0,
        "credit": 19500.0,
        "memo": "Opening unpaid invoice",
    },
]
TURN_IDS: dict[str, OrderResult] = {}
NEXT_ORDER = 1025
_BOOKS = threading.Lock()
NEXT_JOURNAL = 1


def add_shop(shop_code: str, shop_name: str, gstin: str) -> None:
    """A new shop starts as cash on delivery with no credit. The practice shops stay as they are."""
    with _BOOKS:
        SHOPS[shop_code] = {
            "name": shop_name,
            "gstin": gstin,
            "term_code": "COD",
            "due_days": 0,
            "kind": "cod",
            "discount_pct": 0.02,
            "balance": 0.0,
            "limit": 0.0,
        }


def _order_lines(slots: Slots):
    if slots.lines:
        return slots.lines
    if slots.product_text and slots.qty is not None and slots.unit is not None:
        from .contract import Line

        return [Line(product_text=slots.product_text, qty=slots.qty, unit=slots.unit)]
    return []


def _money(shop: dict, lines) -> Money:
    goods = round(sum(PRICES[line.product_text][0] * line.qty for line in lines), 2)
    discount = round(goods * shop["discount_pct"], 2)
    taxable = round(goods - discount + DELIVERY_EX_GST, 2)
    gst = round(taxable * 0.05, 2)
    cgst = round(gst / 2, 2)
    sgst = round(gst - cgst, 2)
    total = round(goods - discount + DELIVERY_EX_GST + cgst + sgst, 2)
    return Money(
        goods_ex_gst=goods,
        discount=discount,
        delivery_ex_gst=DELIVERY_EX_GST,
        cgst=cgst,
        sgst=sgst,
        total=total,
    )


def check_refill(shop_code: str, slots: Slots, active_order_code: str | None, confirm_on: date) -> CheckResult:
    with _BOOKS:
        return _check_refill(shop_code, slots, active_order_code, confirm_on)


def _check_refill(shop_code: str, slots: Slots, active_order_code: str | None, confirm_on: date) -> CheckResult:
    shop = SHOPS[shop_code]
    lines = _order_lines(slots)
    if slots.days is None or not lines:
        return CheckResult(ok=False, phase="collecting", reason="missing_slot")
    for item in lines:
        price_row = PRICES.get(item.product_text)
        if price_row is None:
            return CheckResult(ok=False, phase="collecting", reason="missing_slot")
        item.unit = price_row[1]
    money = _money(shop, lines)
    product = lines[0].product_text
    price_row = PRICES[product]
    if shop["kind"] == "credit" and shop["balance"] + money.total > shop["limit"]:
        return CheckResult(
            ok=False,
            phase="collecting",
            reason="credit_limit",
            say={"balance": shop["balance"], "limit": shop["limit"], "currency": "INR"},
        )
    quote_id = f"q_{shop_code}_{product}_{lines[0].qty}"
    due = confirm_on + timedelta(days=shop["due_days"])
    payment = Payment(
        term_code=shop["term_code"],
        due_days=shop["due_days"],
        due_date=due.isoformat(),
        kind=shop["kind"],
    )
    summary = Summary(
        product_name=", ".join(PRICES[item.product_text][2] for item in lines),
        qty=lines[0].qty,
        unit=lines[0].unit,
        days=slots.days,
        shop_name=shop["name"],
    )
    QUOTES[quote_id] = {
        "shop_code": shop_code,
        "slots": slots.model_dump(),
        "money": money.model_dump(),
        "payment": payment.model_dump(),
        "summary": summary.model_dump(),
        "active_order_code": active_order_code,
    }
    phase = "quoted_amendment" if active_order_code else "quoted"
    return CheckResult(
        ok=True,
        phase=phase,
        quote_id=quote_id,
        summary=summary,
        money=money,
        payment=payment,
    )


def commit_order(shop_code: str, quote_id: str, client_turn_id: str) -> OrderResult:
    with _BOOKS:
        return _commit_order(shop_code, quote_id, client_turn_id)


def _commit_order(shop_code: str, quote_id: str, client_turn_id: str) -> OrderResult:
    global NEXT_ORDER
    if client_turn_id in TURN_IDS:
        return TURN_IDS[client_turn_id]
    quote = QUOTES.get(quote_id)
    if quote is None or quote["shop_code"] != shop_code:
        return OrderResult(ok=False, reason="missing_slot")
    if quote.get("used"):
        return OrderResult(ok=False, reason="cannot_deliver")
    money = quote["money"]
    payment = quote["payment"]
    slots = quote["slots"]
    active = quote["active_order_code"]
    summary = quote["summary"]
    if active and active in ORDERS:
        previous_money = ORDERS[active]["money"]
        previous_total = ORDERS[active]["total"]
        previous_slots = ORDERS[active].get("slots", slots)
        version = ORDERS[active]["version"] + 1
        ORDERS[active].update(
            {
                "qty": slots["qty"],
                "unit": slots["unit"],
                "days": slots["days"],
                "product_name": summary["product_name"],
                "total": money["total"],
                "money": money,
                "slots": slots,
                "note": slots.get("note", ""),
                "version": version,
                "status": "placed",
            }
        )
        EVENTS.append(
            {
                "order_code": active,
                "version": version,
                "event_type": "amended",
                "before_total": previous_total,
                "after_total": money["total"],
            }
        )
        _post_difference(active, shop_code, summary["shop_name"], previous_money, money, previous_slots, slots)
        if payment["term_code"] == "COD":
            _post_receipt(active, shop_code, summary["shop_name"], round(money["total"] - previous_total, 2))
        result = OrderResult(
            ok=True,
            order_code=active,
            version=version,
            action="update",
            total=money["total"],
            previous_total=previous_total,
            difference=round(money["total"] - previous_total, 2),
            due_date=payment["due_date"],
            term_code=payment["term_code"],
        )
    else:
        code = f"ORD-{NEXT_ORDER}"
        NEXT_ORDER += 1
        ORDERS[code] = {
            "order_code": code,
            "shop_code": shop_code,
            "shop_name": summary["shop_name"],
            "product_name": summary["product_name"],
            "qty": slots["qty"],
            "unit": slots["unit"],
            "days": slots["days"],
            "total": money["total"],
            "money": money,
            "version": 1,
            "term_code": payment["term_code"],
            "due_date": payment["due_date"],
            "status": "placed",
            "slots": slots,
            "note": slots.get("note", ""),
        }
        EVENTS.append(
            {
                "order_code": code,
                "version": 1,
                "event_type": "created",
                "before_total": None,
                "after_total": money["total"],
            }
        )
        _post_sale(code, shop_code, summary["shop_name"], money, slots)
        if payment["term_code"] == "COD":
            _post_receipt(code, shop_code, summary["shop_name"], money["total"])
        result = OrderResult(
            ok=True,
            order_code=code,
            version=1,
            action="insert",
            total=money["total"],
            due_date=payment["due_date"],
            term_code=payment["term_code"],
        )
    quote["used"] = True
    TURN_IDS[client_turn_id] = result
    return result


def _cogs(slots: dict) -> float:
    rows = slots.get("lines") or [{"product_text": slots["product_text"], "qty": slots["qty"]}]
    return round(sum(COSTS[row["product_text"]] * row["qty"] for row in rows), 2)


def _post_receipt(order_code: str, shop_code: str, shop_name: str, amount: float) -> None:
    """Cash collected on a COD order. Debit cash, credit the receivable the invoice opened."""
    if not amount:
        return
    _append_journal(
        order_code,
        shop_code,
        shop_name,
        "Receipt",
        [
            ("CASH", "Cash", amount, 0),
            ("AR", "Accounts receivable", 0, amount),
        ],
    )


def _post_sale(order_code: str, shop_code: str, shop_name: str, money: dict, slots: dict) -> None:
    cogs = _cogs(slots)
    lines = [
        ("AR", "Accounts receivable", money["total"], 0),
        ("SALES", "Sales", 0, money["goods_ex_gst"]),
        ("DELIVERY", "Delivery income", 0, money["delivery_ex_gst"]),
        ("CGST", "CGST payable", 0, money["cgst"]),
        ("SGST", "SGST payable", 0, money["sgst"]),
        ("COGS", "COGS", cogs, 0),
        ("INV", "Inventory", 0, cogs),
    ]
    if money["discount"]:
        lines.insert(1, ("DISC", "Sales discount", money["discount"], 0))
    _append_journal(order_code, shop_code, shop_name, "Invoice", lines)


def _post_difference(order_code: str, shop_code: str, shop_name: str, before: dict, after: dict, before_slots: dict, after_slots: dict) -> None:
    goods = round(after["goods_ex_gst"] - before["goods_ex_gst"], 2)
    discount = round(after["discount"] - before["discount"], 2)
    cgst = round(after["cgst"] - before["cgst"], 2)
    sgst = round(after["sgst"] - before["sgst"], 2)
    total = round(after["total"] - before["total"], 2)
    cogs = round(_cogs(after_slots) - _cogs(before_slots), 2)
    lines = [
        ("AR", "Accounts receivable", total, 0),
        ("SALES", "Sales", 0, goods),
        ("CGST", "CGST payable", 0, cgst),
        ("SGST", "SGST payable", 0, sgst),
        ("COGS", "COGS", cogs, 0),
        ("INV", "Inventory", 0, cogs),
    ]
    if discount:
        lines.insert(1, ("DISC", "Sales discount", discount, 0))
    _append_journal(order_code, shop_code, shop_name, "Amendment", lines)


def _append_journal(order_code: str, shop_code: str, shop_name: str, memo: str, lines: list[tuple]) -> None:
    global NEXT_JOURNAL
    journal_id = f"J-{NEXT_JOURNAL}"
    NEXT_JOURNAL += 1
    for number, (code, name, debit, credit) in enumerate(lines, start=1):
        if debit < 0:
            credit = round(credit - debit, 2)
            debit = 0
        if credit < 0:
            debit = round(debit - credit, 2)
            credit = 0
        if debit == 0 and credit == 0:
            continue
        JOURNAL.append(
            {
                "journal_id": journal_id,
                "line_no": number,
                "account_code": code,
                "account_name": name,
                "shop_code": shop_code,
                "shop_name": shop_name,
                "order_code": order_code,
                "debit": debit if debit > 0 else 0,
                "credit": credit if credit > 0 else 0,
                "memo": memo,
            }
        )


def cancel_open(order_code: str | None) -> OrderResult:
    with _BOOKS:
        return _cancel_open(order_code)


def _cancel_open(order_code: str | None) -> OrderResult:
    if order_code and order_code in ORDERS:
        ORDERS[order_code]["status"] = "cancelled"
        return OrderResult(ok=True, order_code=order_code, action="cancel")
    return OrderResult(ok=True, action="none")
