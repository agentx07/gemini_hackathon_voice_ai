"""Postgres access. Every books write runs inside one transaction from connect().

A pool of 10 connections serves simultaneous orders. A request that cannot get a
connection in 5 seconds raises PoolTimeout instead of opening a connection without limit.
"""

from decimal import ROUND_HALF_UP, Decimal

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

WAREHOUSE_KEY = 1
CENT = Decimal("0.01")
_pool: ConnectionPool | None = None


def connect():
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            settings.database_url,
            min_size=0,
            max_size=10,
            timeout=5,
            kwargs={"row_factory": dict_row},
            open=True,
        )
    return _pool.connection()


def database_url() -> str:
    return settings.database_url


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def as_float(value) -> float:
    return float(value)
