"""Text of each shop turn, kept apart from the order.

The live Gemini session is temporary. This store keeps the final text of what
the shop said and what the warehouse replied. Audio is not stored. Messages
older than 30 days are deleted. The order row is a different record and stays.
"""

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from .config import settings

logger = logging.getLogger("app.chat")
KEEP_DAYS = 30

_LOCK = threading.Lock()
_THREADS: dict[str, dict] = {}
_MESSAGES: list[dict] = []
_ready = False
_TRANSLATE = ThreadPoolExecutor(max_workers=2, thread_name_prefix="chat-en")


def open_thread(shop_code: str) -> str:
    conversation_id = uuid4().hex
    if settings.books_mode == "db":
        _open_db(conversation_id, shop_code)
    else:
        with _LOCK:
            _THREADS[conversation_id] = {"shop_code": shop_code, "order_code": None}
    return conversation_id


def append(conversation_id: str | None, role: str, body: str, language: str, phase: str, body_en: str = "") -> None:
    """Save one line. body_en is the English for a line in another language. If it is empty, it is added a moment later."""
    text = (body or "").strip()
    if not conversation_id or not text or role not in ("shop", "warehouse"):
        return
    language = language or "en"
    english = (body_en or "").strip()
    if settings.books_mode == "db":
        message_id = _append_db(conversation_id, role, text, language, phase or "", english)
        if language != "en" and not english:
            _TRANSLATE.submit(_add_english_db, message_id, text)
        return
    with _LOCK:
        thread = _THREADS.get(conversation_id)
        if thread is None:
            return
        message = {
            "conversation_id": conversation_id,
            "role": role,
            "body": text,
            "body_en": english,
            "language": language,
            "phase": phase or "",
            "at": _now(),
        }
        _MESSAGES.append(message)
    if language != "en" and not english:
        _TRANSLATE.submit(_add_english_memory, message)


def translate(text: str) -> str:
    """Plain English for a line spoken in another language. Empty if Gemini is off or fails."""
    if not settings.gemini_configured:
        return ""
    try:
        from google.genai import types

        from .gemini import _client

        response = _client().models.generate_content(
            model=settings.gemini_model,
            contents=f"Translate to plain English. Keep numbers and order codes as they are. Reply with the translation only.\n\n{text}",
            config=types.GenerateContentConfig(temperature=0, max_output_tokens=300),
        )
        return (response.text or "").strip()[:500]
    except Exception:
        logger.warning("chat.translate_failed")
        return ""


def _add_english_memory(message: dict) -> None:
    message["body_en"] = translate(message["body"])


def _add_english_db(message_id: int | None, text: str) -> None:
    if not message_id:
        return
    english = translate(text)
    if not english:
        return
    from .db import connect

    try:
        with connect() as conn:
            conn.execute("update conversation_message set body_en = %s where message_id = %s", (english, message_id))
    except Exception:
        logger.exception("chat.english_save_failed")


def attach(conversation_id: str | None, order_code: str | None) -> None:
    if not conversation_id or not order_code:
        return
    if settings.books_mode == "db":
        _attach_db(conversation_id, order_code)
        return
    with _LOCK:
        thread = _THREADS.get(conversation_id)
        if thread is None:
            return
        current = thread.get("order_code")
        if current and current != order_code:
            return
        thread["order_code"] = order_code


def for_shop(shop_code: str) -> dict[str, list[dict]]:
    """Messages for this shop's placed orders, keyed by order code."""
    purge()
    if settings.books_mode == "db":
        return _for_shop_db(shop_code)
    with _LOCK:
        grouped: dict[str, list[dict]] = {}
        for message in _MESSAGES:
            thread = _THREADS.get(message["conversation_id"])
            if thread is None or thread["shop_code"] != shop_code or not thread.get("order_code"):
                continue
            grouped.setdefault(thread["order_code"], []).append(_public(message))
        return grouped


def for_order(order_code: str) -> list[dict]:
    """Every line tied to this order. The manager call is the one that may cross shops."""
    purge()
    if settings.books_mode == "db":
        return _for_order_db(order_code)
    with _LOCK:
        lines = []
        for message in _MESSAGES:
            thread = _THREADS.get(message["conversation_id"])
            if thread is not None and thread.get("order_code") == order_code:
                lines.append(_public(message))
        return lines


def for_thread(conversation_id: str | None, shop_code: str) -> list[dict]:
    if not conversation_id:
        return []
    purge()
    if settings.books_mode == "db":
        return _for_thread_db(conversation_id, shop_code)
    with _LOCK:
        thread = _THREADS.get(conversation_id)
        if thread is None or thread["shop_code"] != shop_code:
            return []
        return [_public(message) for message in _MESSAGES if message["conversation_id"] == conversation_id]


def purge(now: datetime | None = None) -> int:
    """Delete transcript lines older than 30 days. Orders are not touched."""
    cutoff = (now or _now()) - timedelta(days=KEEP_DAYS)
    if settings.books_mode == "db":
        return _purge_db(cutoff)
    with _LOCK:
        before = len(_MESSAGES)
        _MESSAGES[:] = [message for message in _MESSAGES if message["at"] >= cutoff]
        return before - len(_MESSAGES)


def stamp_order(order_code: str, when: datetime) -> None:
    """Move one order's transcript back in time so the retention delete can be proved."""
    if settings.books_mode == "db":
        _stamp_db(order_code, when)
        return
    with _LOCK:
        for message in _MESSAGES:
            thread = _THREADS.get(message["conversation_id"])
            if thread is not None and thread.get("order_code") == order_code:
                message["at"] = when


def _public(message: dict) -> dict:
    at = message["at"]
    return {
        "role": message["role"],
        "body": message["body"],
        "body_en": message.get("body_en") or "",
        "language": message["language"],
        "at": at.isoformat() if isinstance(at, datetime) else at,
    }


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure() -> None:
    global _ready
    if _ready:
        return
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            create table if not exists conversation (
              conversation_id text primary key,
              shop_key smallint not null references dim_shop (shop_key),
              order_code text references fact_order (order_code),
              started_at timestamptz not null default now()
            )
            """
        )
        cur.execute(
            """
            create table if not exists conversation_message (
              message_id bigint generated always as identity primary key,
              conversation_id text not null references conversation (conversation_id),
              shop_key smallint not null references dim_shop (shop_key),
              role text not null check (role in ('shop', 'warehouse')),
              body text not null,
              body_en text not null default '',
              language text not null default 'en',
              phase text not null default '',
              created_at timestamptz not null default now()
            )
            """
        )
        cur.execute("alter table conversation_message add column if not exists body_en text not null default ''")
        cur.execute(
            "create index if not exists conversation_order on conversation (order_code)"
        )
        cur.execute(
            "create index if not exists conversation_message_thread on conversation_message (conversation_id, message_id)"
        )
        cur.execute(
            "create index if not exists conversation_message_shop_time on conversation_message (shop_key, created_at)"
        )
    _ready = True


def _open_db(conversation_id: str, shop_code: str) -> None:
    _ensure()
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            insert into conversation (conversation_id, shop_key)
            select %s, shop_key from dim_shop where shop_code = %s
            """,
            (conversation_id, shop_code),
        )
        if cur.rowcount != 1:
            raise KeyError(shop_code)


def _append_db(conversation_id: str, role: str, body: str, language: str, phase: str, body_en: str = "") -> int | None:
    _ensure()
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            insert into conversation_message (conversation_id, shop_key, role, body, body_en, language, phase)
            select c.conversation_id, c.shop_key, %s, %s, %s, %s, %s
            from conversation c
            where c.conversation_id = %s
            returning message_id
            """,
            (role, body, body_en, language, phase, conversation_id),
        )
        row = cur.fetchone()
        return row["message_id"] if row else None


def _attach_db(conversation_id: str, order_code: str) -> None:
    _ensure()
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            update conversation
            set order_code = %s
            where conversation_id = %s and (order_code is null or order_code = %s)
            """,
            (order_code, conversation_id, order_code),
        )


def _for_shop_db(shop_code: str) -> dict[str, list[dict]]:
    _ensure()
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            select c.order_code, m.role, m.body, m.body_en, m.language, m.created_at
            from conversation_message m
            join conversation c on c.conversation_id = m.conversation_id
            join dim_shop s on s.shop_key = c.shop_key
            where s.shop_code = %s and c.order_code is not null
            order by c.order_code, m.message_id
            """,
            (shop_code,),
        )
        grouped: dict[str, list[dict]] = {}
        for row in cur.fetchall():
            grouped.setdefault(row["order_code"], []).append(_public({**row, "at": row["created_at"]}))
        return grouped


def _for_order_db(order_code: str) -> list[dict]:
    _ensure()
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            select m.role, m.body, m.body_en, m.language, m.created_at
            from conversation_message m
            join conversation c on c.conversation_id = m.conversation_id
            where c.order_code = %s
            order by m.message_id
            """,
            (order_code,),
        )
        return [_public({**row, "at": row["created_at"]}) for row in cur.fetchall()]


def _for_thread_db(conversation_id: str, shop_code: str) -> list[dict]:
    _ensure()
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            select m.role, m.body, m.body_en, m.language, m.created_at
            from conversation_message m
            join conversation c on c.conversation_id = m.conversation_id
            join dim_shop s on s.shop_key = c.shop_key
            where c.conversation_id = %s and s.shop_code = %s
            order by m.message_id
            """,
            (conversation_id, shop_code),
        )
        return [_public({**row, "at": row["created_at"]}) for row in cur.fetchall()]


def _purge_db(cutoff: datetime) -> int:
    _ensure()
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute("delete from conversation_message where created_at < %s", (cutoff,))
        return cur.rowcount or 0


def _stamp_db(order_code: str, when: datetime) -> None:
    _ensure()
    from .db import connect

    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            update conversation_message m
            set created_at = %s
            from conversation c
            where c.conversation_id = m.conversation_id and c.order_code = %s
            """,
            (when, order_code),
        )
