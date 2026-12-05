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
from .understand import classify, read_slots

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
        reply = _reply(state, "I didn't catch that. Hold the button and say it again.")
        state["turns"][client_turn_id] = reply
        return reply
    except Exception:
        logger.exception("gemini.failed")
        reply = _reply(state, "I didn't catch that. Hold the button and say it again.")
        state["turns"][client_turn_id] = reply
        return reply

    state["language"] = heard.language
    state["transcript"] = heard.transcript
    log_event(logger, "turn.audio", shop_code=state["shop_code"], phase=before, kind=heard.kind, language=heard.language, transcript=heard.transcript)
    day = confirm_on or date.today()
    if heard.kind == "unclear":
        reply = _reply(state, "I didn't catch that. Hold the button and say it again.")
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
    if kind == "no":
        cancel_open(state["shop_code"], state["order_code"])
        kept = state["shop_code"]
        fresh = _fresh(kept)
        fresh["token"] = state["token"]
        state.clear()
        state.update(fresh)
        return _reply(state, "Cancelled. Nothing was sent.")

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
        return _reply(state, _ask(gaps[0]))

    if state["order_code"] and state["phase"] == "placed" and state["slots"].qty != previous_qty:
        state["phase"] = "awaiting_amend_yes"
        return _reply(
            state,
            f"Change {state['order_code']} from {previous_qty:g} {state['slots'].unit} to {state['slots'].qty:g} {state['slots'].unit}? The payment term stays.",
        )

    state["phase"] = "awaiting_summary_yes"
    shop = "Anna Nagar" if state["shop_code"] == "anna-nagar" else "T Nagar"
    slot = state["slots"]
    return _reply(
        state,
        f"{slot.qty:g} {slot.unit} {slot.product_text}, in {slot.days} day, to {shop}. Is that right?",
    )


def _yes(state: dict, client_turn_id: str, confirm_on: date) -> dict:
    phase = state["phase"]
    if can_check(phase):
        result = check_refill(state["shop_code"], state["slots"], state["order_code"] if phase == "awaiting_amend_yes" else None, confirm_on)
        if not result.ok:
            if result.reason == "credit_limit" and result.say:
                state["phase"] = "collecting"
                return _reply(
                    state,
                    f"This shop owes Rs {result.say['balance']:g}. The limit is Rs {result.say['limit']:g}. I cannot place this refill.",
                )
            state["phase"] = "placed" if state["order_code"] else "collecting"
            return _reply(state, "We cannot do that quantity by that date. The open order stays as it was.")
        state["phase"] = result.phase
        state["quote_id"] = result.quote_id
        money = result.money
        payment = result.payment
        assert money and payment
        return _reply(
            state,
            f"Total Rs {money.total:.2f}. {payment.term_code}. Due {payment.due_date}. Place this refill?",
        )

    if can_commit(phase):
        result = commit_order(state["shop_code"], state["quote_id"], client_turn_id)
        if not result.ok or result.order_code is None:
            return _reply(state, "I could not save that. The order was not written.")
        state["order_code"] = result.order_code
        state["phase"] = "placed"
        if result.action == "update":
            return _reply(
                state,
                f"{result.order_code} is now version {result.version}. New total Rs {result.total:.2f}. Difference Rs {result.difference:.2f}. Term {result.term_code}. Due {result.due_date}.",
            )
        return _reply(
            state,
            f"Order {result.order_code}. Total Rs {result.total:.2f}. {result.term_code}. Due {result.due_date}.",
        )

    return _reply(state, "Say the product, the quantity, and whether you need it in 1, 2, or 4 days.")


def _ask(gap: str) -> str:
    if gap == "product":
        return "Which product? Rice, dal, oil, or soap?"
    if gap == "qty" or gap == "unit":
        return "How many kg, litres, or pieces?"
    return "In 1, 2, or 4 days?"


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


def _reply(state: dict, text: str) -> dict:
    return {
        "reply_text": text,
        "phase": state["phase"],
        "order_code": state["order_code"],
        "shop_code": state["shop_code"],
        "language": state.get("language", "en"),
        "transcript": state.get("transcript", ""),
    }


def _now() -> datetime:
    return datetime.now(timezone.utc)
