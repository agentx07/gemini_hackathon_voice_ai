"""One record of every spoken exchange, kept for the shop and for the manager.

The write runs off the request thread, so saving the chat never adds to the reply time.
BOOKS_MODE=db also stores it in Postgres (conversation_turn). Mock mode keeps it in memory.
"""

import logging
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .config import settings
from .db import connect

logger = logging.getLogger("app.chat")

MEMORY: deque[dict] = deque(maxlen=2000)
_LOCK = threading.Lock()
_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chat")  # saves, in order
_TRANSLATE = ThreadPoolExecutor(max_workers=2, thread_name_prefix="chat-en")  # slow, so kept apart


def _row(session_id: str, shop_code: str, order_code: str | None, role: str, text: str, text_en: str, language: str, phase: str | None) -> dict:
    return {
        "session_id": session_id,
        "shop_code": shop_code,
        "order_code": order_code,
        "role": role,
        "text": text,
        "text_en": text_en,
        "language": language,
        "phase": phase,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def record(
    session_id: str,
    shop_code: str,
    order_code: str | None,
    said: str,
    said_en: str,
    said_language: str,
    reply: str,
    reply_en: str,
    reply_language: str,
    phase: str | None = None,
) -> None:
    """Save what the shopkeeper said and what the agent answered."""
    rows = []
    if said.strip():
        rows.append(_row(session_id, shop_code, order_code, "shopkeeper", said.strip(), said_en.strip(), said_language, phase))
    if reply.strip():
        rows.append(_row(session_id, shop_code, order_code, "agent", reply.strip(), reply_en.strip(), reply_language, phase))
    if not rows:
        return
    with _LOCK:
        MEMORY.extend(rows)
    _POOL.submit(_finish, rows)


def _translate(text: str) -> str:
    """English for a reply that was spoken in another language. Runs in the background."""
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


def _finish(rows: list[dict]) -> None:
    """Save at once. The English line for a reply in another language follows a moment later."""
    if settings.books_mode == "db":
        _save(rows)
    if any(not row["text_en"] and row["language"] != "en" for row in rows):
        _TRANSLATE.submit(_add_english, rows)


def _add_english(rows: list[dict]) -> None:
    for row in rows:
        if row["text_en"] or row["language"] == "en":
            continue
        row["text_en"] = _translate(row["text"])
        if row["text_en"] and row.get("id") and settings.books_mode == "db":
            try:
                with connect() as conn:
                    conn.execute("update conversation_turn set text_en = %s where id = %s", (row["text_en"], row["id"]))
            except Exception:
                logger.exception("chat.english_save_failed")


def _save(rows: list[dict]) -> None:
    try:
        with connect() as conn:
            with conn.cursor() as cur:
                for row in rows:
                    cur.execute(
                        """
                        insert into conversation_turn
                          (session_id, shop_code, order_code, role, text, text_en, language, phase)
                        values (%(session_id)s, %(shop_code)s, %(order_code)s, %(role)s, %(text)s, %(text_en)s, %(language)s, %(phase)s)
                        returning id
                        """,
                        row,
                    )
                    row["id"] = cur.fetchone()["id"]
    except Exception:
        logger.exception("chat.save_failed")


def _public(row: dict) -> dict:
    return {
        "role": row["role"],
        "text": row["text"],
        "text_en": row.get("text_en") or "",
        "language": row.get("language") or "en",
        "shop_code": row.get("shop_code"),
        "order_code": row.get("order_code"),
        "phase": row.get("phase"),
        "at": row["created_at"] if isinstance(row["created_at"], str) else row["created_at"].isoformat(),
    }


def for_session(session_id: str, limit: int = 100) -> list[dict]:
    with _LOCK:
        rows = [row for row in MEMORY if row["session_id"] == session_id]
    return [_public(row) for row in rows[-limit:]]


def for_manager(shop_code: str | None = None, order_code: str | None = None, limit: int = 200) -> list[dict]:
    limit = max(1, min(int(limit), 500))
    if settings.books_mode == "db":
        try:
            with connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        select * from (
                          select role, text, text_en, language, shop_code, order_code, phase, created_at, id
                          from conversation_turn
                          where (%(shop)s::text is null or shop_code = %(shop)s)
                            and (%(order)s::text is null or session_id in (
                                  select session_id from conversation_turn where order_code = %(order)s))
                          order by id desc limit %(limit)s
                        ) latest order by id
                        """,
                        {"shop": shop_code, "order": order_code, "limit": limit},
                    )
                    return [_public(row) for row in cur.fetchall()]
        except Exception:
            logger.exception("chat.read_failed")
    with _LOCK:
        snapshot = list(MEMORY)
    sessions = {row["session_id"] for row in snapshot if order_code and row["order_code"] == order_code}
    rows = [
        row
        for row in snapshot
        if (not shop_code or row["shop_code"] == shop_code) and (not order_code or row["session_id"] in sessions)
    ]
    return [_public(row) for row in rows[-limit:]]
