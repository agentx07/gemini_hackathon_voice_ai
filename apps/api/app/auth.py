"""Username and password. The password is checked against an Argon2id hash.

Local mock sign-in reads apps/api/local_accounts.json. That file is not in git.
Database mode reads app_user and keeps one session row per account.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from .config import settings

logger = logging.getLogger("app.auth")

HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
LOCK_AFTER = 5
LOCK_FOR = timedelta(minutes=15)
SESSION_HOURS = 12

# Unknown names are checked against this hash so the reply time matches a real account.
DUMMY_HASH = "$argon2id$v=19$m=19456,t=2,p=1$+hC6L6ggR9UDweibmrAxhA$tBpbHhKE5c0a5yL+ngEqsNGzJpYgdKAqFwRF+MSdZ7M"


@dataclass(frozen=True)
class Account:
    username: str
    password_hash: str
    role: str
    shop_code: str | None
    display_name: str
    shop_name: str | None


def _load_accounts() -> dict[str, Account]:
    path = Path(__file__).resolve().parents[1] / "local_accounts.json"
    if not path.is_file():
        return {}
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.exception("accounts.unreadable")
        return {}
    found: dict[str, Account] = {}
    for row in rows:
        name = str(row.get("username", "")).strip().lower()
        if not name or not row.get("password_hash"):
            continue
        found[name] = Account(
            name,
            str(row["password_hash"]),
            str(row.get("role") or "shop"),
            row.get("shop_code"),
            str(row.get("display_name") or name),
            row.get("shop_name"),
        )
    return found


ACCOUNTS: dict[str, Account] = _load_accounts()
_ACCOUNTS_FILE = threading.Lock()

# username -> (failed count, locked until)
_FAILS: dict[str, tuple[int, datetime | None]] = {}


class BadLogin(Exception):
    pass


class AlreadySignedIn(Exception):
    pass


class SessionGone(Exception):
    pass


def account_for(username: str) -> Account | None:
    return ACCOUNTS.get(_name(username))


def add_shop_account(account: Account) -> None:
    """Remember a shop login on this laptop. The file keeps the hash and leaves the password out."""
    path = Path(__file__).resolve().parents[1] / "local_accounts.json"
    with _ACCOUNTS_FILE:
        ACCOUNTS[account.username] = account
        rows: list = []
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    rows = loaded
            except (OSError, json.JSONDecodeError):
                logger.exception("accounts.unreadable")
                rows = []
        rows = [row for row in rows if str(row.get("username", "")).strip().lower() != account.username]
        rows.append(
            {
                "username": account.username,
                "password_hash": account.password_hash,
                "role": "shop",
                "shop_code": account.shop_code,
                "display_name": account.display_name,
                "shop_name": account.shop_name,
            }
        )
        path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")


def verify(username: str, password: str) -> Account:
    name = _name(username)
    secret = password if isinstance(password, str) else ""
    if len(secret) > 128:
        secret = secret[:128]
    if settings.books_mode == "db":
        return _verify_db(name, secret)
    return _verify_memory(name, secret)


def claim(username: str, token: str) -> None:
    """One live database session per account. Mock mode keeps that rule in memory."""
    if settings.books_mode != "db":
        return
    digest = _digest(token)
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute("select user_id from app_user where username = %s for update", (username,))
        row = cur.fetchone()
        if row is None:
            raise BadLogin()
        user_id = row["user_id"]
        cur.execute(
            """
            delete from app_session
            where user_id = %s
              and (expires_at <= now() or last_seen_at <= now() - make_interval(mins => %s))
            """,
            (user_id, settings.session_idle_minutes),
        )
        cur.execute("select 1 from app_session where user_id = %s", (user_id,))
        if cur.fetchone() is not None:
            raise AlreadySignedIn()
        cur.execute(
            """
            insert into app_session (token_hash, user_id, expires_at)
            values (%s, %s, now() + make_interval(hours => %s))
            """,
            (digest, user_id, SESSION_HOURS),
        )


def release(token: str) -> None:
    if settings.books_mode != "db" or not token:
        return
    try:
        from .db import connect

        with connect() as conn:
            cur = conn.cursor()
            cur.execute("delete from app_session where token_hash = %s", (_digest(token),))
    except Exception:
        logger.exception("session.release_failed")


def touch(token: str) -> None:
    if settings.books_mode != "db" or not token:
        return
    from psycopg_pool import PoolTimeout

    from .db import connect

    try:
        with connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                update app_session
                set last_seen_at = now()
                where token_hash = %s
                  and expires_at > now()
                """,
                (_digest(token),),
            )
            if cur.rowcount == 0:
                raise SessionGone()
    except PoolTimeout:
        logger.warning("session.touch_busy")
    except SessionGone:
        raise
    except Exception:
        logger.exception("session.touch_failed")


def _verify_memory(name: str, password: str) -> Account:
    account = ACCOUNTS.get(name)
    if _locked(name):
        _matches(account.password_hash if account else DUMMY_HASH, password)
        raise BadLogin()
    if account is None or not _matches(account.password_hash, password):
        if account is None:
            _matches(DUMMY_HASH, password)
        _fail(name)
        raise BadLogin()
    _FAILS.pop(name, None)
    return account


def _verify_db(name: str, password: str) -> Account:
    from .db import connect

    try:
        with connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                select u.username, u.password_hash, u.role, u.failed_attempts, u.locked_until,
                       u.display_name, s.shop_code, s.shop_name
                from app_user u
                left join dim_shop s on s.shop_key = u.shop_key
                where u.username = %s and u.active
                """,
                (name,),
            )
            row = cur.fetchone()
    except Exception:
        logger.exception("login.store_failed")
        raise BadLogin() from None
    if row is None:
        _matches(DUMMY_HASH, password)
        raise BadLogin()
    locked = row["locked_until"] is not None and row["locked_until"] > _now()
    if locked or not _matches(row["password_hash"], password):
        if not locked:
            attempts = int(row["failed_attempts"]) + 1
            locked_until = _now() + LOCK_FOR if attempts >= LOCK_AFTER else None
            with connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    "update app_user set failed_attempts = %s, locked_until = %s where username = %s",
                    (attempts, locked_until, name),
                )
        raise BadLogin()
    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            "update app_user set failed_attempts = 0, locked_until = null where username = %s",
            (name,),
        )
    return Account(
        row["username"],
        row["password_hash"],
        row["role"],
        row["shop_code"],
        row["display_name"],
        row["shop_name"],
    )


def _matches(password_hash: str, password: str) -> bool:
    try:
        return HASHER.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def _locked(name: str) -> bool:
    count, until = _FAILS.get(name, (0, None))
    if until is not None and until > _now():
        return True
    if until is not None and until <= _now():
        _FAILS.pop(name, None)
    return False


def _fail(name: str) -> None:
    count, until = _FAILS.get(name, (0, None))
    if until is not None and until > _now():
        return
    count += 1
    locked_until = _now() + LOCK_FOR if count >= LOCK_AFTER else None
    _FAILS[name] = (count, locked_until)


def _name(username: str) -> str:
    return username.strip().lower() if isinstance(username, str) else ""


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)
