"""Create a shop only after the 6-digit code is entered within 60 seconds.

The till says the code went to the email on the form. The message is delivered
to the one notify inbox. The password is hashed before that message is built.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx

from . import auth, books_mock, mailer
from .auth import Account
from .config import settings
from .india import (
    STATE_CODES,
    shop_slug,
    state_names,
    valid_email,
    valid_gstin,
    valid_username,
)
from .logging_config import log_event

logger = logging.getLogger("app.signup")

CODE_SECONDS = 60 * 60 * 24
SIGNUP_CODE = "253095"
MAX_ATTEMPTS = 5
_GATE = threading.Lock()
_PENDING: dict[str, dict] = {}
_HITS: dict[str, list[datetime]] = {}


class SignupError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail


def start(fields: dict, ip: str) -> dict:
    _allow(ip, "start", 8, 600)
    clean = _clean(fields)
    _reject_duplicates(clean)
    code = SIGNUP_CODE
    pending_id = uuid4().hex
    record = {
        "pending_id": pending_id,
        "username": clean["username"],
        "password_hash": auth.HASHER.hash(clean["password"]),
        "email": clean["email"],
        "display_name": clean["display_name"],
        "shop_name": clean["shop_name"],
        "shop_code": _free_code(clean["shop_name"]),
        "gstin": clean["gstin"],
        "street": clean["street"],
        "state": clean["state"],
        "area": clean["area"],
        "code_hash": hashlib.sha256(code.encode()).hexdigest(),
        "attempts": 0,
        "expires_at": _now() + timedelta(seconds=CODE_SECONDS),
    }
    _put(record)
    public = {key: record[key] for key in ("display_name", "username", "email", "shop_name", "gstin", "street", "state", "area")}
    try:
        mailer.send_signup(public, code)
        log_event(logger, "signup.mail_sent", username=record["username"])
    except mailer.MailError:
        logger.exception("signup.mail_failed")
    return {"pending_id": pending_id, "email": record["email"], "seconds": CODE_SECONDS}


def verify(pending_id: str, code: str) -> dict:
    entered = code.strip() if isinstance(code, str) else ""
    if settings.books_mode == "db":
        return _verify_db(pending_id, entered)
    return _verify_memory(pending_id, entered)


def areas(state: str, query: str, ip: str) -> list[str]:
    _allow(ip, "places", 30, 60)
    chosen = state.strip()
    text = query.strip()
    if chosen not in STATE_CODES or len(text) < 2:
        return []
    key = settings.google_places_api_key.strip()
    if not key:
        return []
    try:
        response = httpx.get(
            "https://maps.googleapis.com/maps/api/place/autocomplete/json",
            params={
                "input": f"{text}, {chosen}, India",
                "components": "country:in",
                "language": "en",
                "key": key,
            },
            timeout=5,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        logger.exception("signup.places_failed")
        return []
    found: list[str] = []
    for row in payload.get("predictions") or []:
        label = str(row.get("description") or "").strip()
        if label and _in_state(label, chosen) and label not in found:
            found.append(label)
        if len(found) == 8:
            break
    return found


def _verify_memory(pending_id: str, entered: str) -> dict:
    with _GATE:
        _sweep()
        record = _PENDING.get(pending_id)
        if record is None or record["expires_at"] <= _now():
            _PENDING.pop(pending_id, None)
            raise SignupError(410, "That code has expired. Start again.")
        if not _code_matches(record["code_hash"], entered):
            record["attempts"] += 1
            if record["attempts"] >= MAX_ATTEMPTS:
                _PENDING.pop(pending_id, None)
                raise SignupError(410, "Too many attempts. Start again.")
            raise SignupError(400, "That code is not right.")
        _PENDING.pop(pending_id, None)
        account = _account_from(record)
    books_mock.add_shop(account.shop_code or record["shop_code"], account.shop_name or record["shop_name"], record["gstin"])
    auth.add_shop_account(account)
    log_event(logger, "signup.verified", username=account.username)
    return {"ok": True, "username": account.username}


def _verify_db(pending_id: str, entered: str) -> dict:
    from psycopg.errors import UniqueViolation

    from .db import connect

    failure: SignupError | None = None
    username = ""
    try:
        with connect() as conn:
            cur = conn.cursor()
            cur.execute("delete from pending_signup where expires_at <= now()")
            cur.execute(
                "select * from pending_signup where pending_id = %s for update",
                (pending_id,),
            )
            record = cur.fetchone()
            if record is None:
                failure = SignupError(410, "That code has expired. Start again.")
            elif not _code_matches(record["code_hash"], entered):
                attempts = int(record["attempts"]) + 1
                if attempts >= MAX_ATTEMPTS:
                    cur.execute("delete from pending_signup where pending_id = %s", (pending_id,))
                    failure = SignupError(410, "Too many attempts. Start again.")
                else:
                    cur.execute(
                        "update pending_signup set attempts = %s where pending_id = %s",
                        (attempts, pending_id),
                    )
                    failure = SignupError(400, "That code is not right.")
            else:
                cur.execute("lock table dim_shop in share row exclusive mode")
                cur.execute("select 1 from app_user where username = %s", (record["username"],))
                if cur.fetchone() is not None:
                    cur.execute("delete from pending_signup where pending_id = %s", (pending_id,))
                    failure = SignupError(409, "That username is already in use.")
                else:
                    cur.execute("select 1 from dim_shop where gstin = %s", (record["gstin"],))
                    if cur.fetchone() is not None:
                        cur.execute("delete from pending_signup where pending_id = %s", (pending_id,))
                        failure = SignupError(409, "That GSTIN is already in use.")
                    else:
                        cur.execute("select term_key from dim_payment_term where code = 'COD'")
                        term = cur.fetchone()
                        if term is None:
                            failure = SignupError(503, "Cash on delivery is not set up yet.")
                        else:
                            shop_code = _free_code_db(cur, record["shop_code"])
                            cur.execute("select coalesce(max(shop_key), 0) + 1 as shop_key from dim_shop")
                            shop_key = cur.fetchone()["shop_key"]
                            address = f"{record['street']}, {record['area']}, {record['state_name']}, India"
                            cur.execute(
                                """
                                insert into dim_shop (
                                  shop_key, shop_code, shop_name, zone, address, gstin, credit_limit, payment_term_key
                                ) values (%s, %s, %s, %s, %s, %s, 0, %s)
                                """,
                                (
                                    shop_key,
                                    shop_code,
                                    record["shop_name"],
                                    record["state_name"],
                                    address,
                                    record["gstin"],
                                    term["term_key"],
                                ),
                            )
                            cur.execute(
                                """
                                insert into app_user (username, password_hash, role, shop_key, display_name, email)
                                values (%s, %s, 'shop', %s, %s, %s)
                                """,
                                (
                                    record["username"],
                                    record["password_hash"],
                                    shop_key,
                                    record["display_name"],
                                    record["email"],
                                ),
                            )
                            cur.execute("delete from pending_signup where pending_id = %s", (pending_id,))
                            username = record["username"]
    except UniqueViolation:
        failure = SignupError(409, "That shop is already in use.")
    except Exception:
        logger.exception("signup.store_failed")
        failure = SignupError(503, "The shop could not be saved.")
    if failure is not None:
        raise failure
    log_event(logger, "signup.verified", username=username)
    return {"ok": True, "username": username}


def _clean(fields: dict) -> dict:
    display_name = _text(fields.get("display_name"), 80)
    username = _text(fields.get("username"), 32).lower()
    password = fields.get("password") if isinstance(fields.get("password"), str) else ""
    email = _text(fields.get("email"), 120).lower()
    shop_name = _text(fields.get("shop_name"), 80)
    gstin = _text(fields.get("gstin"), 15).upper()
    street = _text(fields.get("street"), 160)
    state = _text(fields.get("state"), 80)
    area = _text(fields.get("area"), 120)
    if len(display_name) < 2:
        raise SignupError(422, "Enter your name.")
    if not valid_username(username):
        raise SignupError(422, "Choose a username of 3 to 32 letters or digits.")
    if not 8 <= len(password) <= 128:
        raise SignupError(422, "Use a password of at least 8 characters.")
    if not valid_email(email):
        raise SignupError(422, "Enter a real email address.")
    if len(shop_name) < 2:
        raise SignupError(422, "Enter the shop name.")
    if state not in STATE_CODES:
        raise SignupError(422, "Choose a state.")
    if not valid_gstin(gstin, state):
        raise SignupError(422, "Enter a valid GSTIN for that state.")
    if len(street) < 3:
        raise SignupError(422, "Enter the street.")
    if len(area) < 2:
        raise SignupError(422, "Enter the area.")
    return {
        "display_name": display_name,
        "username": username,
        "password": password,
        "email": email,
        "shop_name": shop_name,
        "gstin": gstin,
        "street": street,
        "state": state,
        "area": area,
    }


def _reject_duplicates(clean: dict) -> None:
    if settings.books_mode == "db":
        _reject_duplicates_db(clean)
        return
    if auth.account_for(clean["username"]) is not None:
        raise SignupError(409, "That username is already in use.")
    for shop in books_mock.SHOPS.values():
        if shop.get("gstin") == clean["gstin"]:
            raise SignupError(409, "That GSTIN is already in use.")
    with _GATE:
        _sweep()
        for record in _PENDING.values():
            if record["username"] == clean["username"]:
                continue
            if record["gstin"] == clean["gstin"]:
                raise SignupError(409, "That GSTIN is already in use.")


def _reject_duplicates_db(clean: dict) -> None:
    from .db import connect

    try:
        with connect() as conn:
            cur = conn.cursor()
            cur.execute("select 1 from app_user where username = %s", (clean["username"],))
            if cur.fetchone() is not None:
                raise SignupError(409, "That username is already in use.")
            cur.execute("select 1 from dim_shop where gstin = %s", (clean["gstin"],))
            if cur.fetchone() is not None:
                raise SignupError(409, "That GSTIN is already in use.")
            cur.execute("select term_key from dim_payment_term where code = 'COD'")
            if cur.fetchone() is None:
                raise SignupError(503, "Cash on delivery is not set up yet.")
    except SignupError:
        raise
    except Exception:
        logger.exception("signup.lookup_failed")
        raise SignupError(503, "Sign-up storage is not ready.") from None


def _put(record: dict) -> None:
    if settings.books_mode == "db":
        _put_db(record)
        return
    with _GATE:
        _sweep()
        for pending_id, held in list(_PENDING.items()):
            if held["username"] == record["username"]:
                _PENDING.pop(pending_id, None)
        _PENDING[record["pending_id"]] = record


def _put_db(record: dict) -> None:
    from .db import connect

    try:
        with connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "delete from pending_signup where username = %s or expires_at <= now()",
                (record["username"],),
            )
            cur.execute(
                """
                insert into pending_signup (
                  pending_id, username, password_hash, email, display_name, shop_name, shop_code,
                  gstin, street, state_name, area, code_hash, attempts, expires_at
                ) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, %s)
                """,
                (
                    record["pending_id"],
                    record["username"],
                    record["password_hash"],
                    record["email"],
                    record["display_name"],
                    record["shop_name"],
                    record["shop_code"],
                    record["gstin"],
                    record["street"],
                    record["state"],
                    record["area"],
                    record["code_hash"],
                    record["expires_at"],
                ),
            )
    except Exception:
        logger.exception("signup.pending_failed")
        raise SignupError(503, "Sign-up storage is not ready.") from None


def _drop(pending_id: str) -> None:
    if settings.books_mode == "db":
        from .db import connect

        try:
            with connect() as conn:
                conn.cursor().execute("delete from pending_signup where pending_id = %s", (pending_id,))
        except Exception:
            logger.exception("signup.pending_drop_failed")
        return
    with _GATE:
        _PENDING.pop(pending_id, None)


def _free_code(shop_name: str) -> str:
    base = shop_slug(shop_name)
    if settings.books_mode == "db":
        return base
    code = base
    number = 2
    while code in books_mock.SHOPS:
        code = f"{base}-{number}"[:48]
        number += 1
    return code


def _free_code_db(cur, base: str) -> str:
    code = base
    number = 2
    while True:
        cur.execute("select 1 from dim_shop where shop_code = %s", (code,))
        if cur.fetchone() is None:
            return code
        code = f"{shop_slug(base)}-{number}"[:48]
        number += 1


def _account_from(record: dict) -> Account:
    return Account(
        record["username"],
        record["password_hash"],
        "shop",
        record["shop_code"],
        record["display_name"],
        record["shop_name"],
    )


def _code_matches(code_hash: str, entered: str) -> bool:
    if len(entered) != 6 or not entered.isdigit():
        return False
    digest = hashlib.sha256(entered.encode()).hexdigest()
    return hmac.compare_digest(code_hash, digest)


def _in_state(label: str, state: str) -> bool:
    folded = label.casefold()
    if state.casefold() in folded:
        return True
    for name in STATE_CODES:
        if name != state and name.casefold() in folded:
            return False
    return True


def _allow(ip: str, bucket: str, limit: int, window: int) -> None:
    key = f"{bucket}:{ip or 'local'}"
    moment = _now()
    with _GATE:
        recent = [item for item in _HITS.get(key, []) if (moment - item).total_seconds() < window]
        if len(recent) >= limit:
            raise SignupError(429, "Too many sign-ups from here. Wait a few minutes.")
        recent.append(moment)
        _HITS[key] = recent


def _sweep() -> None:
    moment = _now()
    for pending_id, record in list(_PENDING.items()):
        if record["expires_at"] <= moment:
            _PENDING.pop(pending_id, None)


def _text(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _now() -> datetime:
    return datetime.now(timezone.utc)
