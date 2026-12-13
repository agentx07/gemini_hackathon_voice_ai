"""A confirmed order writes every product onto fact_order_line, not only the first."""

import os
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
os.environ.setdefault("BOOKS_MODE", "mock")

from app.contract import Line, Slots  # noqa: E402
from app.fulfillment import _wanted, price_order  # noqa: E402
from app.orders import _insert_order, _quote_lines  # noqa: E402


def _rows():
    return [
        {"product_key": 1, "product_name": "Rice", "qty": 10, "price_ex_gst": 80, "gst_rate": "0.05"},
        {"product_key": 2, "product_name": "Dal", "qty": 2, "price_ex_gst": 70, "gst_rate": "0.05"},
        {"product_key": 3, "product_name": "Oil", "qty": 1, "price_ex_gst": 200, "gst_rate": "0.05"},
    ]


def test_one_product_keeps_the_old_total():
    totals, lines = price_order(
        [{"product_key": 1, "product_name": "Rice", "qty": 10, "price_ex_gst": 80, "gst_rate": "0.05"}],
        2,
        100,
    )
    assert len(lines) == 1
    assert totals["total"] == Decimal("928.20")
    assert Decimal(lines[0]["line_total"]) == Decimal("928.20")


def test_three_products_each_get_a_line_and_the_totals_add_up():
    totals, lines = price_order(_rows(), 2, 100)
    assert [row["product_key"] for row in lines] == [1, 2, 3]
    assert totals["goods"] == Decimal("1140.00")
    assert totals["total"] == Decimal("1278.06")
    assert sum(Decimal(row["line_total"]) for row in lines) == totals["total"]
    assert sum(Decimal(row["delivery_ex_gst"]) for row in lines) == Decimal("100.00")
    assert Decimal(lines[0]["delivery_ex_gst"]) == Decimal("100.00")
    assert Decimal(lines[1]["delivery_ex_gst"]) == Decimal("0.00")


def test_slots_without_a_line_list_still_count_as_one_item():
    assert len(_wanted(Slots(product_text="rice", qty=2, unit="kg", days=1))) == 1
    assert len(_wanted(Slots(
        lines=[
            Line(product_text="rice", qty=2, unit="kg"),
            Line(product_text="dal", qty=1, unit="kg"),
        ],
        days=2,
    ))) == 2


class _Cursor:
    def __init__(self, costs):
        self.costs = costs
        self.lines = []
        self.reserved = []
        self._sql = ""

    def execute(self, sql, params=None):
        self._sql = " ".join(sql.split())
        if "insert into fact_order_line" in self._sql:
            self.lines.append(params)
        if "inventory_balance set reserved" in self._sql:
            self.reserved.append(params)

    def fetchone(self):
        if "dim_payment_term" in self._sql:
            return {"code": "COD", "kind": "cod"}
        if "journal_seq" in self._sql:
            return {"jid": "J-1"}
        if "order_code_seq" in self._sql:
            return {"n": 1100}
        if "dim_product" in self._sql:
            product_key = self._params_key()
            return {"price_ex_gst": Decimal("80"), "cost_ex_gst": self.costs[product_key]}
        if "on_hand" in self._sql:
            return {"on_hand": Decimal("500"), "reserved": Decimal("0")}
        if "full_date" in self._sql:
            return {"full_date": date(2026, 12, 7)}
        return None

    def fetchall(self):
        return [
            {"code": code, "account_key": index}
            for index, code in enumerate(["AR", "DISC", "SALES", "DELIVERY", "CGST", "SGST", "COGS", "INV"], start=1)
        ]

    def _params_key(self):
        return None


class _Recording(_Cursor):
    def execute(self, sql, params=None):
        self._params = params
        super().execute(sql, params)

    def _params_key(self):
        return int(self._params[0])


def test_commit_inserts_one_order_line_per_product():
    _totals, lines = price_order(_rows(), 2, 100)
    quote = {
        "shop_key": 2,
        "product_key": 1,
        "qty": 10,
        "days": 2,
        "term_key": 1,
        "due_date_key": 20261207,
        "delivery_date_key": 20261207,
        "goods_ex_gst": "1140.00",
        "discount": "22.80",
        "delivery_ex_gst": "100.00",
        "cgst": "30.43",
        "sgst": "30.43",
        "total": "1278.06",
        "lines": lines,
    }
    assert [row["product_key"] for row in _quote_lines(quote)] == [1, 2, 3]
    cursor = _Recording({1: Decimal("60"), 2: Decimal("50"), 3: Decimal("150")})
    result = _insert_order(cursor, quote)
    assert result.ok and result.order_code == "ORD-1100"
    assert [params[1] for params in cursor.lines] == [1, 2, 3]
    assert [params[2] for params in cursor.lines] == [Decimal("10"), Decimal("2"), Decimal("1")]
    assert [(params[1], params[0]) for params in cursor.reserved] == [
        (1, Decimal("10")),
        (2, Decimal("2")),
        (3, Decimal("1")),
    ]


if __name__ == "__main__":
    test_one_product_keeps_the_old_total()
    test_three_products_each_get_a_line_and_the_totals_add_up()
    test_slots_without_a_line_list_still_count_as_one_item()
    test_commit_inserts_one_order_line_per_product()
    print("order lines ok")
