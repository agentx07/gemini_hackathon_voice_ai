"""One shop turn. Gemini will replace the text parser. The phase rules stay."""

import hashlib
import hmac
import logging
import re
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from . import chat
from .config import settings
from .erp_read import warehouse_name
from .contract import Slots
from .gemini import GeminiHeardError, GeminiNotConfigured, Heard, hear
from .fulfillment import check_refill
from .logging_config import log_event
from .orders import cancel_open, commit_order
from .phases import can_check, can_commit
from .say import arrive_label, line, spoken_items, spoken_unit
from .understand import CANON_UNIT, canonical_product, classify, days_from_words, detect_language, language_from_clip, read_slots

logger = logging.getLogger("app.turns")
IDLE = timedelta(minutes=settings.session_idle_minutes)
SESSIONS: dict[str, dict] = {}
MANAGERS: dict[str, datetime] = {}


def open_session(shop_code: str) -> dict:
    if shop_code not in ("anna-nagar", "t-nagar", "kilpauk"):
        raise KeyError(shop_code)
    token = uuid4().hex
    SESSIONS[token] = _fresh(shop_code)
    log_event(logger, "session.open", shop_code=shop_code, token_tail=token[-6:])
    return {"token": token, "shop_code": shop_code, "phase": "collecting"}


def current_session(token: str) -> dict:
    return _public(_live(token))


def new_order(token: str) -> dict:
    state = _live(token)
    shop = state["shop_code"]
    language = state.get("language", "en")
    fresh = _fresh(shop)
    fresh["token"] = token
    fresh["language"] = language
    state.clear()
    state.update(fresh)
    SESSIONS[token] = state
    log_event(logger, "session.new_order", shop_code=shop, token_tail=token[-6:])
    return _public(state)


def open_manager(code: str) -> dict:
    expected = settings.manager_code.strip()
    given = code.strip()
    try:
        same = bool(expected) and hmac.compare_digest(given, expected)
    except (TypeError, ValueError):
        same = False
    if not same:
        raise KeyError(code)
    token = uuid4().hex
    MANAGERS[token] = _now()
    log_event(logger, "manager.open", token_tail=token[-6:])
    return {"token": token, "role": "manager", "warehouse_name": warehouse_name()}


def manager_live(token: str) -> bool:
    opened = MANAGERS.get(token)
    if opened is None:
        return False
    if _now() - opened > IDLE:
        MANAGERS.pop(token, None)
        return False
    MANAGERS[token] = _now()
    return True


def take_turn(token: str, text: str, client_turn_id: str, confirm_on: date | None = None) -> dict:
    state = _live(token)
    if client_turn_id in state["turns"]:
        log_event(logger, "turn.replay", shop_code=state["shop_code"], client_turn_id=client_turn_id)
        return state["turns"][client_turn_id]
    state["last_active"] = _now()
    state["language"] = detect_language(text, state.get("language", "en"))
    kind = classify(text)
    before = state["phase"]
    log_event(
        logger,
        "turn.start",
        shop_code=state["shop_code"],
        phase=before,
        kind=kind,
        client_turn_id=client_turn_id,
        text=text,
    )
    state["transcript"] = text
    state["transcript_en"] = ""
    reply = _apply(state, kind, text, client_turn_id, confirm_on or date.today())
    state["turns"][client_turn_id] = reply
    _save_chat(token, state, text, "", state["language"], reply)
    log_event(
        logger,
        "turn.done",
        shop_code=state["shop_code"],
        from_phase=before,
        phase=state["phase"],
        order_code=state["order_code"],
    )
    return reply


def _save_chat(token: str, state: dict, said: str, said_en: str, said_language: str, reply: dict) -> None:
    chat.record(
        session_id=_session_id(token),
        shop_code=state["shop_code"],
        order_code=state.get("order_code"),
        said=said,
        said_en=said_en,
        said_language=said_language,
        reply=reply.get("reply_text", ""),
        reply_en="",
        reply_language=reply.get("language", "en"),
        phase=reply.get("phase"),
    )


def _session_id(token: str) -> str:
    return hashlib.sha1(token.encode()).hexdigest()[:16]


def chat_for(token: str) -> list[dict]:
    _live(token)
    return chat.for_session(_session_id(token))


def chat_for_manager(token: str, shop_code: str | None, order_code: str | None, limit: int) -> list[dict]:
    if not manager_live(token):
        raise KeyError(token)
    return chat.for_manager(shop_code, order_code, limit)


def take_audio_turn(token: str, audio: bytes, mime_type: str, client_turn_id: str, confirm_on: date | None = None) -> dict:
    state = _live(token)
    if client_turn_id in state["turns"]:
        log_event(logger, "turn.replay", shop_code=state["shop_code"], client_turn_id=client_turn_id)
        return state["turns"][client_turn_id]
    state["last_active"] = _now()
    before = state["phase"]
    card = _hear_card(state)
    try:
        heard = hear(audio, mime_type, card)
    except GeminiNotConfigured:
        raise
    except GeminiHeardError as exc:
        log_event(logger, "turn.unheard", shop_code=state["shop_code"], code=exc.code)
        reply = _reply(state, line(state.get("language", "en"), "unheard"))
        state["turns"][client_turn_id] = reply
        return reply
    except Exception:
        logger.exception("gemini.failed")
        reply = _reply(state, line(state.get("language", "en"), "unheard"))
        state["turns"][client_turn_id] = reply
        return reply

    if _garbled(heard.transcript):
        # Korean, Chinese, Cyrillic and similar scripts only appear when the model hallucinates on a tiny or very
        # noisy clip. Ask again instead of acting on it.
        log_event(logger, "turn.garbled", shop_code=state["shop_code"], transcript=heard.transcript)
        heard = Heard(kind="unclear", language="en")
    state["transcript"] = heard.transcript
    state["transcript_en"] = heard.english
    if _keeps_the_same_day(heard.transcript):
        heard.days = None
    elif heard.days is None:
        # The model sometimes leaves days empty for "ondu dina" or "char din me". Read the words ourselves.
        spoken = days_from_words(heard.transcript) or days_from_words(heard.english)
        if spoken:
            heard.days = spoken  # type: ignore[assignment]
    state["language"] = _language_after_clip(state, heard)
    day = confirm_on or date.today()
    state["confirm_on"] = day
    kind = _kind_from_audio(heard)
    log_event(logger, "turn.audio", shop_code=state["shop_code"], phase=before, kind=kind, language=state["language"], transcript=heard.transcript)
    if kind == "unclear":
        reply = _restate(state)
    elif kind in ("yes", "no", "repeat"):
        reply = _apply(state, kind, heard.transcript, client_turn_id, day)
    else:
        slots = _merge_slots(state["slots"], heard)
        if not heard.items and heard.transcript:
            slots = read_slots(heard.transcript, slots)
        reply = _fill_slots(state, slots, client_turn_id, day)
    state["turns"][client_turn_id] = reply
    _save_chat(token, state, heard.transcript, heard.english, state["language"], reply)
    log_event(logger, "turn.done", shop_code=state["shop_code"], from_phase=before, phase=state["phase"], order_code=state["order_code"])
    return reply


_ALIEN_SCRIPTS = re.compile(r"[Ͱ-ϿЀ-ӿ֐-׿฀-๿ᄀ-ᇿ぀-ヿ㐀-鿿가-힯]")


def _garbled(transcript: str) -> bool:
    return bool(_ALIEN_SCRIPTS.search(transcript or ""))


def _hear_card(state: dict) -> dict:
    """What the listener may know. No phase, no saved day, no language: the model copied those into short clips
    (a clip of "in two days" came back as "yes", and as days 4 from the card)."""
    slot = state["slots"]
    known = {key: value for key, value in (("product", slot.product_text), ("qty", slot.qty), ("unit", slot.unit)) if value}
    card: dict = {"known": known} if known else {}
    gaps = slot.missing() if state["phase"] == "collecting" else []
    if gaps:
        card["just_asked"] = {"product": "product", "qty": "quantity", "unit": "quantity", "days": "days"}.get(gaps[0], gaps[0])
    return card


def _language_after_clip(state: dict, heard: Heard) -> str:
    session = state.get("language", "en")
    if heard.kind == "unclear" and not heard.items and heard.days is None and heard.language == "en":
        return session  # only noise was heard. The model says "en" by default, so do not switch on it
    return language_from_clip(heard.transcript or "", heard.language, session)


def _kind_from_audio(heard: Heard) -> str:
    guessed = classify(heard.transcript) if heard.transcript else "unclear"
    if heard.kind in ("yes", "no", "repeat"):
        if guessed == "slots":
            return "slots"
        return heard.kind
    if heard.kind == "unclear":
        if heard.items or guessed == "slots" or heard.days is not None:
            return "slots"
        return "unclear"
    if guessed in ("yes", "no", "repeat") and not heard.items:
        return guessed
    # The model already read the day or the goods. The word parser only knows digits, so "दो दिन" looks like nothing to it.
    if guessed == "slots" or heard.items or heard.days is not None:
        return "slots"
    return "unclear"


def _merge_slots(current: Slots, heard: Heard) -> Slots:
    from .contract import Line

    if heard.items:
        lines = []
        for item in heard.items:
            name = canonical_product(item.product_text)
            if not name:
                continue
            lines.append(Line(product_text=name, qty=item.qty, unit=CANON_UNIT.get(name, item.unit)))
        if not lines:
            lines = list(current.lines)
    else:
        lines = list(current.lines)
    first = lines[0] if lines else None
    return Slots(
        product_text=None if first is None else first.product_text,
        qty=None if first is None else first.qty,
        unit=None if first is None else first.unit,
        days=current.days if heard.days is None else heard.days,
        lines=lines,
        note=heard.note or current.note,
    )


def _apply(state: dict, kind: str, text: str, client_turn_id: str, confirm_on: date) -> dict:
    state["confirm_on"] = confirm_on
    if state["phase"] == "placed" and kind != "slots":
        return _reply(state, "")
    if kind in ("unclear", "repeat"):
        return _restate(state)

    if kind == "no":
        language = state.get("language", "en")
        cancel_open(state["shop_code"], state["order_code"])
        kept = state["shop_code"]
        fresh = _fresh(kept)
        fresh["token"] = state["token"]
        fresh["language"] = language
        state.clear()
        state.update(fresh)
        return _reply(state, line(language, "cancel"))

    if kind == "yes":
        return _yes(state, client_turn_id, confirm_on)

    return _fill_slots(state, read_slots(text, state["slots"]), client_turn_id, confirm_on)


def _fill_slots(state: dict, slots: Slots, client_turn_id: str, confirm_on: date) -> dict:
    del client_turn_id
    state["confirm_on"] = confirm_on
    if state["phase"] == "placed" and state.get("order_code") and (slots.missing() or slots.qty == state["slots"].qty):
        return _reply(state, "")
    previous_qty = state["slots"].qty
    state["slots"] = _known_products(slots)
    gaps = state["slots"].missing()
    if gaps:
        state["phase"] = "collecting"
        _remember(state, "ask")
        return _reply(state, line(state.get("language", "en"), _ask_key(gaps[0])))

    if state["order_code"] and state["phase"] == "placed" and state["slots"].qty != previous_qty:
        state["phase"] = "awaiting_amend_yes"
        state["money"] = None
        state["payment"] = None
        _remember(state, "amend", previous_qty=previous_qty)
        return _reply(
            state,
            line(
                state.get("language", "en"),
                "amend",
                order=state["order_code"],
                previous=previous_qty,
                qty=state["slots"].qty,
                unit=spoken_unit(state.get("language", "en"), state["slots"].unit),
            ),
        )

    state["phase"] = "awaiting_summary_yes"
    state["money"] = None
    state["payment"] = None
    language = state.get("language", "en")
    _remember(state, "summary")
    return _reply(state, line(language, "summary", **_order_fields(state)))


def _known_products(slots: Slots) -> Slots:
    from .contract import Line

    lines = []
    for item in slots.lines:
        name = canonical_product(item.product_text)
        if not name:
            continue
        lines.append(Line(product_text=name, qty=item.qty, unit=CANON_UNIT.get(name, item.unit)))  # type: ignore[arg-type]
    if not lines:
        return slots
    first = lines[0]
    return slots.model_copy(update={"lines": lines, "product_text": first.product_text, "qty": first.qty, "unit": first.unit})


def _yes(state: dict, client_turn_id: str, confirm_on: date) -> dict:
    state["confirm_on"] = confirm_on
    state["slots"] = _known_products(state["slots"])
    phase = state["phase"]
    if can_check(phase):
        result = check_refill(state["shop_code"], state["slots"], state["order_code"] if phase == "awaiting_amend_yes" else None, confirm_on)
        if not result.ok:
            if result.reason == "credit_limit" and result.say:
                state["phase"] = "collecting"
                state["money"] = None
                state["payment"] = None
                _remember(state, "blocked", balance=result.say["balance"], limit=result.say["limit"])
                return _reply(
                    state,
                    line(
                        state.get("language", "en"),
                        "credit",
                        balance=result.say["balance"],
                        limit=result.say["limit"],
                    ),
                )
            if result.reason == "needs_manager":
                state["phase"] = "needs_manager"
                _remember(state, "manager")
                return _reply(state, line(state.get("language", "en"), "manager"))
            if result.reason == "missing_slot":
                return _reply(state, line(state.get("language", "en"), "ask_again"))
            state["phase"] = "placed" if state["order_code"] else "collecting"
            _remember(state, "cannot")
            return _reply(state, line(state.get("language", "en"), "cannot"))
        state["phase"] = result.phase
        state["quote_id"] = result.quote_id
        money = result.money
        payment = result.payment
        assert money and payment
        state["money"] = money.model_dump()
        state["payment"] = payment.model_dump()
        _remember(state, "quote")
        return _reply(
            state,
            line(
                state.get("language", "en"),
                "quote",
                total=money.total,
                **_when_fields(state),
            ),
        )

    if can_commit(phase):
        result = commit_order(state["shop_code"], state["quote_id"], client_turn_id)
        if not result.ok or result.order_code is None:
            return _reply(state, line(state.get("language", "en"), "save_failed"))
        state["order_code"] = result.order_code
        state["phase"] = "placed"
        if result.action == "update":
            _remember(
                state,
                "updated",
                version=result.version,
                difference=result.difference,
                previous_total=result.previous_total,
            )
            return _reply(
                state,
                line(
                    state.get("language", "en"),
                    "updated",
                    order=result.order_code,
                    version=result.version,
                    total=result.total,
                    difference=result.difference,
                    **_when_fields(state),
                ),
            )
        _remember(state, "placed", version=result.version)
        return _reply(
            state,
            line(
                state.get("language", "en"),
                "placed",
                order=result.order_code,
                total=result.total,
                **_when_fields(state),
            ),
        )

    if state["phase"] == "placed":
        return _reply(state, "")
    return _reply(state, line(state.get("language", "en"), "need_slots"))


def _when_fields(state: dict) -> dict:
    slot = state["slots"]
    days = slot.days or 1
    confirm = state.get("confirm_on") or date.today()
    language = state.get("language", "en")
    return {"days": days, "arrives": arrive_label(confirm + timedelta(days=int(days)), language)}


def _keeps_the_same_day(text: str) -> bool:
    if not text:
        return False
    if not re.search(r"us din|is din|usi din|उस दिन|அதே நாள்", text, re.IGNORECASE):
        return False
    return re.search(r"\b[124]\b", text) is None


def _order_fields(state: dict) -> dict:
    language = state.get("language", "en")
    return {"items": spoken_items(language, state["slots"].lines), **_when_fields(state)}


def _restate(state: dict) -> dict:
    language = state.get("language", "en")
    phase = state["phase"]
    slot = state["slots"]
    if phase == "placed":
        return _reply(state, "")
    if phase in ("quoted", "quoted_amendment") and state.get("money"):
        _remember(state, "quote")
        return _reply(
            state,
            line(language, "repeat_quote", total=state["money"]["total"], **_when_fields(state)),
        )
    if phase == "awaiting_amend_yes" and state.get("card"):
        previous = state["card"].get("previous_qty")
        _remember(state, "amend", previous_qty=previous)
        return _reply(
            state,
            line(
                language,
                "repeat_amend",
                order=state.get("order_code") or "",
                previous=previous or 0,
                qty=slot.qty or 0,
                unit=spoken_unit(language, slot.unit),
            ),
        )
    if slot.lines and slot.days:
        return _reply(state, line(language, "repeat_summary", **_order_fields(state)))
    return _reply(state, line(language, "ask_again"))


def _ask_key(gap: str) -> str:
    if gap == "product":
        return "ask_product"
    if gap == "qty" or gap == "unit":
        return "ask_qty"
    return "ask_days"


def _fresh(shop_code: str) -> dict:
    return {
        "token": "",
        "shop_code": shop_code,
        "phase": "collecting",
        "slots": Slots(),
        "quote_id": None,
        "order_code": None,
        "language": "en",
        "transcript": "",
        "money": None,
        "payment": None,
        "card": None,
        "last_active": _now(),
        "turns": {},
    }


def _live(token: str) -> dict:
    state = SESSIONS.get(token)
    if state is None:
        raise KeyError(token)
    if _now() - state["last_active"] > IDLE:
        raise TimeoutError(token)
    return state


def _public(state: dict) -> dict:
    return {
        "shop_code": state["shop_code"],
        "phase": state["phase"],
        "order_code": state["order_code"],
        "slots": state["slots"].model_dump(),
    }


def _remember(state: dict, kind: str, **extra: object) -> None:
    slot = state["slots"]
    state["card"] = {
        "kind": kind,
        "product": slot.product_text,
        "qty": slot.qty,
        "unit": slot.unit,
        "days": slot.days,
        "money": state.get("money"),
        "payment": state.get("payment"),
        "lines": [
            {"product": item.product_text, "qty": item.qty, "unit": item.unit}
            for item in state["slots"].lines
        ],
        "note": state["slots"].note,
        "arrives": _arrive_iso(state),
        "order_code": state.get("order_code"),
        "version": extra.get("version"),
        "difference": extra.get("difference"),
        "previous_total": extra.get("previous_total"),
        "previous_qty": extra.get("previous_qty"),
        "balance": extra.get("balance"),
        "limit": extra.get("limit"),
    }


def _arrive_iso(state: dict) -> str | None:
    days = state["slots"].days
    confirm = state.get("confirm_on")
    if not days or not confirm:
        return None
    return (confirm + timedelta(days=int(days))).isoformat()


def _reply(state: dict, text: str) -> dict:
    return {
        "reply_text": text,
        "phase": state["phase"],
        "order_code": state["order_code"],
        "shop_code": state["shop_code"],
        "language": state.get("language", "en"),
        "transcript": state.get("transcript", ""),
        "transcript_en": state.get("transcript_en", ""),
        "card": state.get("card"),
    }


def _now() -> datetime:
    return datetime.now(timezone.utc)
