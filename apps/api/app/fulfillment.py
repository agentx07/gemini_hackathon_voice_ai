"""Vaibhav replaces the database body. The mock stays until BOOKS_MODE=db."""

import logging
from datetime import date

from .config import settings
from .contract import CheckResult, Slots
from .logging_config import log_event

logger = logging.getLogger("app.fulfillment")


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
        raise NotImplementedError("Vaibhav: read Postgres here. Keep the CheckResult fields identical.")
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
