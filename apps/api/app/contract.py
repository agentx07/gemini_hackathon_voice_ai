"""Shared shapes. Rahul speaks these. Vaibhav returns these. Do not rename fields."""

from typing import Literal

from pydantic import BaseModel


Phase = Literal[
    "collecting",
    "awaiting_summary_yes",
    "quoted",
    "needs_manager",
    "placed",
    "awaiting_amend_yes",
    "quoted_amendment",
    "closed",
]

Reason = Literal[
    "missing_slot",
    "credit_limit",
    "cannot_deliver",
    "needs_manager",
    "not_enough_to_amend",
    "unclear_yes",
]


class Line(BaseModel):
    product_text: str
    qty: float
    unit: Literal["kg", "l", "pc"]


class Slots(BaseModel):
    product_text: str | None = None
    qty: float | None = None
    unit: Literal["kg", "l", "pc"] | None = None
    days: Literal[1, 2, 4] | None = None
    lines: list[Line] = []
    note: str = ""

    def missing(self) -> list[str]:
        gaps: list[str] = []
        if not self.lines:
            gaps.append("product")
        if self.days is None:
            gaps.append("days")
        return gaps


class Money(BaseModel):
    goods_ex_gst: float
    discount: float
    delivery_ex_gst: float
    cgst: float
    sgst: float
    total: float
    currency: str = "INR"


class Payment(BaseModel):
    term_code: str
    due_days: int
    due_date: str
    kind: Literal["credit", "cod", "advance"]


class Summary(BaseModel):
    product_name: str
    qty: float
    unit: str
    days: int
    shop_name: str


class CheckResult(BaseModel):
    ok: bool
    phase: Phase
    quote_id: str | None = None
    summary: Summary | None = None
    money: Money | None = None
    payment: Payment | None = None
    reason: Reason | None = None
    say: dict | None = None


class OrderResult(BaseModel):
    ok: bool
    order_code: str | None = None
    version: int | None = None
    action: Literal["insert", "update", "cancel", "none"] = "none"
    total: float | None = None
    previous_total: float | None = None
    difference: float | None = None
    due_date: str | None = None
    term_code: str | None = None
    reason: Reason | None = None
