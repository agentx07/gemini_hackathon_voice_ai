"""One shop turn. Gemini will replace the text parser. The phase rules stay."""

import logging
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from .config import settings
from .contract import Slots
from .gemini import GeminiHeardError, GeminiNotConfigured, Heard, hear
from .fulfillment import check_refill
from .logging_config import log_event
from .orders import cancel_open, commit_order
from .phases import can_check, can_commit
from .say import line, when_phrase
from .understand import classify, detect_language, read_slots

logger = logging.getLogger("app.turns")
IDLE = timedelta(minutes=settings.session_idle_minutes)
SESSIONS: dict[str, dict] = {}


def open_session(shop_code: str) -> dict:
    if shop_code not in ("anna-nagar", "t-nagar"):
        raise KeyError(shop_code)
    token = uuid4().hex
    SESSIONS[token] = _fresh(shop_code)
    log_event(logger, "session.open", shop_code=shop_code, token_tail=token[-6:])
    return {"token": token, "shop_code": shop_code, "phase": "collecting"}


def resume_session(token: str) -> dict:
    state = _live(token)
    state["last_active"] = _now()
    return _public(state)


def current_session(token: str) -> dict:
    return _public(_live(token))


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
    reply = _apply(state, kind, text, client_turn_id, confirm_on or date.today())
    state["turns"][client_turn_id] = reply
    log_event(
        logger,
        "turn.done",
        shop_code=state["shop_code"],
        from_phase=before,
        phase=state["phase"],
        order_code=state["order_code"],
    )
    return reply


def take_audio_turn(token: str, audio: bytes, mime_type: str, client_turn_id: str, confirm_on: date | None = None) -> dict:
    state = _live(token)
    if client_turn_id in state["turns"]:
        log_event(logger, "turn.replay", shop_code=state["shop_code"], client_turn_id=client_turn_id)
        return state["turns"][client_turn_id]
    state["last_active"] = _now()
    before = state["phase"]
    card = {"phase": before, "slots": state["slots"].model_dump(), "order_code": state["order_code"], "shop_code": state["shop_code"]}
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

    state["language"] = heard.language
    state["transcript"] = heard.transcript
    log_event(logger, "turn.audio", shop_code=state["shop_code"], phase=before, kind=heard.kind, language=heard.language, transcript=heard.transcript)
    day = confirm_on or date.today()
    if heard.kind == "unclear":
        reply = _reply(state, line(state["language"], "unheard"))
    elif heard.kind in ("yes", "no"):
        reply = _apply(state, heard.kind, heard.transcript, client_turn_id, day)
    else:
        reply = _fill_slots(state, _merge_slots(state["slots"], heard), client_turn_id, day)
    state["turns"][client_turn_id] = reply
    log_event(logger, "turn.done", shop_code=state["shop_code"], from_phase=before, phase=state["phase"], order_code=state["order_code"])
    return reply


def _merge_slots(current: Slots, heard: Heard) -> Slots:
    return Slots(
        product_text=heard.product_text or current.product_text,
        qty=current.qty if heard.qty is None else heard.qty,
        unit=heard.unit or current.unit,
        days=current.days if heard.days is None else heard.days,
    )


def _apply(state: dict, kind: str, text: str, client_turn_id: str, confirm_on: date) -> dict:
    if kind == "unclear":
        return _reply(state, line(state.get("language", "en"), "unclear"))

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
    del client_turn_id, confirm_on
    previous_qty = state["slots"].qty
    state["slots"] = slots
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
                unit=state["slots"].unit,
            ),
        )

    state["phase"] = "awaiting_summary_yes"
    state["money"] = None
    state["payment"] = None
    shop = "Anna Nagar" if state["shop_code"] == "anna-nagar" else "T Nagar"
    slot = state["slots"]
    language = state.get("language", "en")
    _remember(state, "summary")
    return _reply(
        state,
        line(
            language,
            "summary",
            qty=slot.qty,
            unit=slot.unit,
            product=slot.product_text,
            when=when_phrase(language, slot.days or 1),
            shop=shop,
        ),
    )


def _yes(state: dict, client_turn_id: str, confirm_on: date) -> dict:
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
                term=payment.term_code,
                due=payment.due_date,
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
                    term=result.term_code,
                    due=result.due_date,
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
                term=result.term_code,
                due=result.due_date,
            ),
        )

    return _reply(state, line(state.get("language", "en"), "need_slots"))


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
        "order_code": state.get("order_code"),
        "version": extra.get("version"),
        "difference": extra.get("difference"),
        "previous_total": extra.get("previous_total"),
        "previous_qty": extra.get("previous_qty"),
        "balance": extra.get("balance"),
        "limit": extra.get("limit"),
    }


def _reply(state: dict, text: str) -> dict:
    return {
        "reply_text": text,
        "phase": state["phase"],
        "order_code": state["order_code"],
        "shop_code": state["shop_code"],
        "language": state.get("language", "en"),
        "transcript": state.get("transcript", ""),
        "card": state.get("card"),
    }


def _now() -> datetime:
    return datetime.now(timezone.utc)
