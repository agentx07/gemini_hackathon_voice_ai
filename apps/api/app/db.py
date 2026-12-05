"""Postgres access. Every books write runs inside one transaction from connect()."""

from decimal import ROUND_HALF_UP, Decimal

import psycopg
from psycopg.rows import dict_row

from .config import settings

WAREHOUSE_KEY = 1
CENT = Decimal("0.01")


def connect() -> psycopg.Connection:
    return psycopg.connect(settings.database_url, row_factory=dict_row)


def database_url() -> str:
    return settings.database_url


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def as_float(value) -> float:
    return float(value)
