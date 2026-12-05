"""Vaibhav replaces the database body. One transaction: order, journal, reservation."""

import logging

from .config import settings
from .contract import OrderResult
from .logging_config import log_event

logger = logging.getLogger("app.orders")


def commit_order(shop_code: str, quote_id: str, client_turn_id: str) -> OrderResult:
    log_event(logger, "commit.start", shop_code=shop_code, quote_id=quote_id, client_turn_id=client_turn_id)
    if settings.books_mode != "db":
        from .books_mock import commit_order as mock_commit

        result = mock_commit(shop_code, quote_id, client_turn_id)
    else:
        raise NotImplementedError("Vaibhav: commit fact_order, fact_journal, and inventory_balance together.")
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


def cancel_open(shop_code: str, order_code: str | None) -> OrderResult:
    log_event(logger, "cancel.start", shop_code=shop_code, order_code=order_code)
    if settings.books_mode != "db":
        from .books_mock import cancel_open as mock_cancel

        return mock_cancel(order_code)
    raise NotImplementedError("Vaibhav: cancel, release reservation, reverse the journal.")
