"""Phase guard. The books are not called until the phase allows it."""

SUMMARY_YES = {"awaiting_summary_yes", "awaiting_amend_yes"}
PRICE_YES = {"quoted", "quoted_amendment"}


def can_check(phase: str) -> bool:
    return phase in SUMMARY_YES


def can_commit(phase: str) -> bool:
    return phase in PRICE_YES
