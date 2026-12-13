"""Vaibhav's check: alias, amendment, credit, stock, delivery, vendor, budget.

BOOKS_MODE=mock keeps the stand-in. BOOKS_MODE=db reads Postgres and saves the quote.
check_refill never reserves stock and never posts a journal.
"""

import logging
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

from psycopg.types.json import Jsonb

from .config import settings
from .contract import CheckResult, Line, Money, Payment, Slots, Summary
from .db import CENT, WAREHOUSE_KEY, as_float, connect, money
from .logging_config import log_event

logger = logging.getLogger("app.fulfillment")

PRODUCT_SQL = """
select p.product_key, p.product_name, p.unit, p.price_ex_gst, p.gst_rate
from dim_product_alias a join dim_product p on p.product_key = a.product_key
where a.alias = %s
"""
SHOP_SQL = """
select s.shop_key, s.shop_name, s.zone, s.credit_limit, s.payment_term_key as term_key
from dim_shop s where s.shop_code = %s
"""
TERM_SQL = "select term_key, code, due_days, discount_pct, kind from dim_payment_term where term_key = %s"
# AR still open on this shop, leaving out the order being amended (its total is replaced).
BALANCE_SQL = """
select coalesce(sum(j.debit - j.credit), 0) as bal
from fact_journal j join dim_account a on a.account_key = j.account_key
where a.code = 'AR' and j.shop_key = %s
  and (%s::text is null or j.order_code is distinct from %s::text)
"""


def _key(day: date) -> int:
    return int(day.strftime("%Y%m%d"))


def _fail(reason: str, phase: str = "collecting", say: dict | None = None) -> CheckResult:
    return CheckResult(ok=False, phase=phase, reason=reason, say=say)


def _wanted(slots: Slots) -> list[Line]:
    if slots.lines:
        return list(slots.lines)
    if slots.product_text and slots.qty is not None and slots.unit is not None:
        return [Line(product_text=slots.product_text, qty=slots.qty, unit=slots.unit)]
    return []


def price_order(rows: list[dict], discount_pct, delivery_fee) -> tuple[dict, list[dict]]:
    """Price every line. Delivery is charged once, on the first line.

    discount_pct is the term percent: 2 means 2 percent. One product keeps the
    same total as before. The line totals add up to the order total.
    """
    goods = money(sum((Decimal(str(row["price_ex_gst"])) * Decimal(str(row["qty"])) for row in rows), Decimal(0)))
    discount = money(goods * Decimal(str(discount_pct)) / Decimal(100))
    delivery = money(delivery_fee)
    rate = Decimal(str(rows[0]["gst_rate"]))
    same_rate = all(Decimal(str(row["gst_rate"])) == rate for row in rows)
    shares: list[dict] = []
    discount_left = discount
    for index, row in enumerate(rows):
        line_goods = money(Decimal(str(row["price_ex_gst"])) * Decimal(str(row["qty"])))
        if index == len(rows) - 1:
            line_discount = discount_left
        elif goods == 0:
            line_discount = Decimal(0)
        else:
            line_discount = money(discount * line_goods / goods)
            discount_left -= line_discount
        line_delivery = delivery if index == 0 else Decimal(0)
        shares.append({"row": row, "goods": line_goods, "discount": line_discount, "delivery": line_delivery})
    if same_rate:
        gst = money((goods - discount + delivery) * rate)
    else:
        gst = money(sum(
            (share["goods"] - share["discount"] + share["delivery"]) * Decimal(str(share["row"]["gst_rate"]))
            for share in shares
        ))
    cgst = money(gst / 2)
    sgst = gst - cgst
    total = goods - discount + delivery + gst
    base = goods - discount + delivery
    cgst_left = cgst
    sgst_left = sgst
    lines: list[dict] = []
    running = Decimal(0)
    for index, share in enumerate(shares):
        part = share["goods"] - share["discount"] + share["delivery"]
        if index == len(shares) - 1:
            line_cgst = cgst_left
            line_sgst = sgst_left
            line_total = total - running
        elif base == 0:
            line_cgst = Decimal(0)
            line_sgst = Decimal(0)
            line_total = part
            running += line_total
        else:
            line_cgst = money(cgst * part / base)
            line_sgst = money(sgst * part / base)
            cgst_left -= line_cgst
            sgst_left -= line_sgst
            line_total = part + line_cgst + line_sgst
            running += line_total
        row = share["row"]
        lines.append({
            "product_key": int(row["product_key"]),
            "product_name": row["product_name"],
            "qty": str(Decimal(str(row["qty"]))),
            "unit_price_ex_gst": str(money(row["price_ex_gst"])),
            "discount": str(share["discount"]),
            "delivery_ex_gst": str(share["delivery"]),
            "cgst": str(line_cgst),
            "sgst": str(line_sgst),
            "line_total": str(line_total),
        })
    totals = {
        "goods": goods,
        "discount": discount,
        "delivery": delivery,
        "cgst": cgst,
        "sgst": sgst,
        "total": total,
    }
    return totals, lines


def _best_vendor(cur, product_key: int, qty: Decimal, days: int) -> dict | None:
    """Full-quantity offers only, lead time inside the days asked, cheapest landed first.

    Landed cost per unit = unit_cost + transport spread over the whole offered lot.
    """
    cur.execute(
        """
        select vo.vendor_key, vo.qty_available, vo.unit_cost, vo.transport_cost,
               b.max_landed_cost_per_unit
        from vendor_offers vo
        join dim_vendor v on v.vendor_key = vo.vendor_key and v.approved
        join budgets b on b.product_key = vo.product_key
        where vo.product_key = %s and vo.qty_available >= %s and vo.lead_days <= %s
        """,
        (product_key, qty, days),
    )
    offers = []
    for row in cur.fetchall():
        landed = Decimal(row["unit_cost"]) + Decimal(row["transport_cost"]) / Decimal(row["qty_available"])
        offers.append((landed.quantize(CENT), row))
    if not offers:
        return None
    offers.sort(key=lambda item: item[0])
    landed, row = offers[0]
    return {"vendor_key": row["vendor_key"], "landed": landed, "budget": Decimal(row["max_landed_cost_per_unit"])}


def _free_stock(cur, product_key: int, order_code: str | None) -> Decimal:
    cur.execute(
        "select on_hand, reserved from inventory_balance where product_key = %s and warehouse_key = %s",
        (product_key, WAREHOUSE_KEY),
    )
    stock = cur.fetchone()
    free = Decimal(stock["on_hand"]) - Decimal(stock["reserved"])
    if order_code:
        cur.execute(
            "select coalesce(sum(qty), 0) as q from fact_order_line where order_code = %s and product_key = %s",
            (order_code, product_key),
        )
        free += Decimal(cur.fetchone()["q"])
    return free


def _vendor_or_fail(cur, shop: dict, product: dict, qty: Decimal, days: int, amending: bool) -> tuple[str, int | None, Decimal | None] | CheckResult:
    if amending:
        return _fail("not_enough_to_amend")
    offer = _best_vendor(cur, product["product_key"], qty, days)
    if offer is None:
        return _fail("cannot_deliver")
    if offer["landed"] > offer["budget"]:
        cur.execute(
            "select 1 from fact_manager_review where shop_key = %s and product_key = %s "
            "and vendor_key = %s and decision is null",
            (shop["shop_key"], product["product_key"], offer["vendor_key"]),
        )
        if cur.fetchone() is None:
            cur.execute(
                "insert into fact_manager_review (shop_key, product_key, vendor_key, landed_cost, approved_max) "
                "values (%s, %s, %s, %s, %s)",
                (shop["shop_key"], product["product_key"], offer["vendor_key"], offer["landed"], offer["budget"]),
            )
        return CheckResult(ok=False, phase="needs_manager", reason="needs_manager")
    return "vendor", offer["vendor_key"], offer["landed"]


def _check_db(conn, shop_code: str, slots: Slots, active_order_code: str | None, confirm_on: date) -> CheckResult:
    cur = conn.cursor()
    wanted = _wanted(slots)
    if not wanted or slots.days is None:
        return _fail("missing_slot")

    cur.execute(SHOP_SQL, (shop_code,))
    shop = cur.fetchone()
    if shop is None:
        return _fail("missing_slot")

    order = None
    if active_order_code:
        cur.execute(
            "select order_code, term_key, due_date_key, version from fact_order "
            "where order_code = %s and shop_key = %s and status = 'placed'",
            (active_order_code, shop["shop_key"]),
        )
        order = cur.fetchone()
        if order is None:
            return _fail("cannot_deliver")
    term_key = order["term_key"] if order else shop["term_key"]
    cur.execute(TERM_SQL, (term_key,))
    term = cur.fetchone()
    cur.execute(
        "select fee_ex_gst, capacity_per_day from delivery_rules where zone = %s and sla_days = %s",
        (shop["zone"], slots.days),
    )
    rule = cur.fetchone()
    if rule is None:
        return _fail("cannot_deliver")

    resolved = []
    held_code = order["order_code"] if order else None
    for item in wanted:
        cur.execute(PRODUCT_SQL, (item.product_text.strip().lower(),))
        product = cur.fetchone()
        if product is None:
            return _fail("missing_slot")
        if product["unit"] != item.unit:
            return _fail("missing_slot", say={"unit": product["unit"]})
        resolved.append((item, product, _free_stock(cur, product["product_key"], held_code)))

    source, vendor_key, landed = "warehouse", None, None
    short = [(item, product) for item, product, free in resolved if free < Decimal(str(item.qty))]
    if short:
        if len(resolved) > 1:
            return _fail("cannot_deliver")
        item, product = short[0]
        outcome = _vendor_or_fail(cur, shop, product, Decimal(str(item.qty)), slots.days, order is not None)
        if isinstance(outcome, CheckResult):
            return outcome
        source, vendor_key, landed = outcome

    priced_rows = [
        {
            "product_key": product["product_key"],
            "product_name": product["product_name"],
            "qty": item.qty,
            "price_ex_gst": product["price_ex_gst"],
            "gst_rate": product["gst_rate"],
        }
        for item, product, _free in resolved
    ]
    totals, lines = price_order(priced_rows, term["discount_pct"], rule["fee_ex_gst"])
    goods, discount, delivery = totals["goods"], totals["discount"], totals["delivery"]
    cgst, sgst, total = totals["cgst"], totals["sgst"], totals["total"]
    first_item, first_product, _free = resolved[0]

    if order:
        cur.execute("select full_date from dim_date where date_key = %s", (order["due_date_key"],))
        due = cur.fetchone()["full_date"]
    else:
        due = confirm_on + timedelta(days=term["due_days"])

    if term["kind"] == "credit":
        cur.execute(BALANCE_SQL, (shop["shop_key"], active_order_code, active_order_code))
        balance = Decimal(cur.fetchone()["bal"])
        if balance + total > Decimal(str(shop["credit_limit"])):
            return _fail(
                "credit_limit",
                say={"balance": as_float(balance), "limit": as_float(shop["credit_limit"]), "currency": "INR"},
            )

    delivery_day = confirm_on + timedelta(days=slots.days)
    cur.execute(
        """
        select count(*) as n from fact_order o join dim_shop s on s.shop_key = o.shop_key
        where s.zone = %s and o.delivery_date_key = %s
          and o.status in ('placed', 'awaiting_payment')
          and (%s::text is null or o.order_code is distinct from %s::text)
        """,
        (shop["zone"], _key(delivery_day), active_order_code, active_order_code),
    )
    if cur.fetchone()["n"] >= rule["capacity_per_day"]:
        return _fail("cannot_deliver")

    quote_id = f"q_{uuid4().hex[:12]}"
    cur.execute(
        """
        insert into quote (quote_id, shop_key, product_key, qty, days, term_key, order_code, base_version,
          source, vendor_key, delivery_date_key, due_date_key, goods_ex_gst, discount, delivery_ex_gst,
          cgst, sgst, total, landed_cost, lines)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            quote_id, shop["shop_key"], first_product["product_key"], Decimal(str(first_item.qty)), slots.days, term["term_key"],
            order["order_code"] if order else None, order["version"] if order else None,
            source, vendor_key, _key(delivery_day), _key(due), goods, discount, delivery, cgst, sgst, total, landed,
            Jsonb(lines),
        ),
    )

    phase = "quoted_amendment" if order else "quoted"
    return CheckResult(
        ok=True,
        phase=phase,
        quote_id=quote_id,
        summary=Summary(
            product_name=", ".join(row["product_name"] for row in lines),
            qty=first_item.qty,
            unit=first_item.unit,
            days=slots.days,
            shop_name=shop["shop_name"],
        ),
        money=Money(
            goods_ex_gst=as_float(goods),
            discount=as_float(discount),
            delivery_ex_gst=as_float(delivery),
            cgst=as_float(cgst),
            sgst=as_float(sgst),
            total=as_float(total),
        ),
        payment=Payment(term_code=term["code"], due_days=term["due_days"], due_date=due.isoformat(), kind=term["kind"]),
    )


def check_refill(shop_code: str, slots: Slots, active_order_code: str | None, confirm_on: date) -> CheckResult:
    log_event(
        logger,
        "check.start",
        shop_code=shop_code,
        product=slots.product_text,
        qty=slots.qty,
        unit=slots.unit,
        days=slots.days,
        active_order_code=active_order_code,
        books_mode=settings.books_mode,
    )
    if settings.books_mode != "db":
        from .books_mock import check_refill as mock_check

        result = mock_check(shop_code, slots, active_order_code, confirm_on)
    else:
        try:
            with connect() as conn:
                result = _check_db(conn, shop_code, slots, active_order_code, confirm_on)
        except Exception as exc:
            from psycopg_pool import PoolTimeout

            if not isinstance(exc, PoolTimeout):
                raise
            log_event(logger, "check.busy", shop_code=shop_code)
            result = _fail("cannot_deliver")
    log_event(
        logger,
        "check.done",
        shop_code=shop_code,
        ok=result.ok,
        phase=result.phase,
        reason=result.reason,
        total=None if result.money is None else result.money.total,
        term=None if result.payment is None else result.payment.term_code,
    )
    return result
