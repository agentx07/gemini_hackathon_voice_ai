"""Gemini hears one clip and returns structured slots. It never returns a price."""

import json
import logging
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ValidationError

from .config import settings
from .logging_config import log_event
from .prompt import HEAR_INSTRUCTION
from .understand import normalize_language

logger = logging.getLogger("app.gemini")

YES_PHASES = ("awaiting_summary_yes", "quoted", "quoted_amendment", "awaiting_amend_yes", "needs_manager")
MAX_AUDIO_BYTES = 2_000_000
MIN_AUDIO_BYTES = 800


class GeminiNotConfigured(RuntimeError):
    """The API key is missing. The text path can still run."""


class GeminiHeardError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class HeardItem(BaseModel):
    product_text: str
    qty: float
    unit: Literal["kg", "l", "pc"]


class Heard(BaseModel):
    transcript: str = ""
    english: str = ""
    kind: Literal["slots", "yes", "no", "repeat", "unclear"] = "unclear"
    product_text: str | None = None
    qty: float | None = None
    unit: Literal["kg", "l", "pc"] | None = None
    days: Literal[1, 2, 4] | None = None
    language: str = "en"
    items: list[HeardItem] = []
    note: str = ""


@lru_cache(maxsize=1)
def _client():
    from google import genai

    return genai.Client(api_key=settings.gemini_api_key)


def warm_up() -> None:
    """Open the connection before the first shopkeeper speaks."""
    if settings.gemini_configured:
        try:
            _client().models.get(model=settings.gemini_model)
        except Exception:
            logger.warning("gemini.warm_up_failed")


def _load_json(raw: str):
    try:
        return json.loads(raw)
    except ValueError:
        # Occasionally the model adds text around the JSON or cuts it short. Take the first complete object.
        start = raw.find("{")
        while start != -1:
            depth = 0
            for index in range(start, len(raw)):
                depth += raw[index] == "{"
                depth -= raw[index] == "}"
                if depth == 0:
                    try:
                        return json.loads(raw[start : index + 1])
                    except ValueError:
                        break
            start = raw.find("{", start + 1)
        raise GeminiHeardError("bad_json") from None


def parse_heard(raw: str | dict) -> Heard:
    data = _load_json(raw) if isinstance(raw, str) else raw
    if isinstance(data, list):  # the model sometimes wraps the answer in a list
        data = next((entry for entry in data if isinstance(entry, dict)), {})
    if not isinstance(data, dict):
        raise GeminiHeardError("bad_json")
    data = dict(data)
    kind = data.get("kind")
    if kind not in ("slots", "yes", "no", "repeat", "unclear"):
        kind = "unclear"
    unit = data.get("unit")
    if unit not in ("kg", "l", "pc"):
        unit = None
    days = data.get("days")
    if days not in (1, 2, 4):
        days = None
    qty = data.get("qty")
    try:
        qty = None if qty is None or qty == "" else float(qty)
    except (TypeError, ValueError):
        qty = None
    if qty is not None and qty <= 0:
        qty = None
    product = data.get("product_text")
    if isinstance(product, str):
        product = product.strip().lower() or None
    else:
        product = None
    language = normalize_language(None if data.get("language") is None else str(data.get("language")), "en")
    transcript = str(data.get("transcript") or "").strip()[:500]
    english = str(data.get("english") or "").strip()[:500]
    note = str(data.get("note") or "").strip()[:240]
    items: list[HeardItem] = []
    for raw_item in data.get("items") or []:
        if not isinstance(raw_item, dict):
            continue
        item_unit = raw_item.get("unit")
        item_product = str(raw_item.get("product_text") or "").strip().lower()
        try:
            item_qty = float(raw_item.get("qty"))
        except (TypeError, ValueError):
            continue
        if item_unit in ("kg", "l", "pc") and item_product and item_qty > 0:
            items.append(HeardItem(product_text=item_product, qty=item_qty, unit=item_unit))
    if not items and product and qty and unit:
        items.append(HeardItem(product_text=product, qty=qty, unit=unit))
    if items:
        product = items[0].product_text
        qty = items[0].qty
        unit = items[0].unit
    try:
        return Heard(
            transcript=transcript,
            english=english,
            kind=kind,
            product_text=product,
            qty=qty,
            unit=unit,
            days=days,
            language=language,
            items=items,
            note=note,
        )
    except ValidationError as exc:
        raise GeminiHeardError("bad_json") from exc


_RACE = ThreadPoolExecutor(max_workers=8, thread_name_prefix="hear")
HEDGE_AFTER_SECONDS = 4.0  # 3.8-flash with thinking off averages 2.5 s, so only a real stall starts a second call
_NO_THINKING_CONTROL = False


def _hedged(call) -> str:
    """Run the call. If it is still going after a few seconds, start a second one and take the first answer."""
    first = _RACE.submit(call)
    done, _ = wait([first], timeout=HEDGE_AFTER_SECONDS)
    if done:
        return first.result()
    second = _RACE.submit(call)
    log_event(logger, "gemini.hedged")
    failure: BaseException | None = None
    pending = {first, second}
    while pending:
        finished, pending = wait(pending, return_when=FIRST_COMPLETED)
        for future in finished:
            try:
                return future.result()
            except Exception as exc:  # the other one may still answer
                failure = exc
    assert failure is not None
    raise failure


def normalize_mime(mime_type: str) -> str:
    base = (mime_type or "audio/webm").split(";", 1)[0].strip().lower()
    if base in ("audio/webm", "audio/mp4", "audio/wav", "audio/mpeg", "audio/ogg"):
        return base
    return "audio/webm"


def hear(audio: bytes, mime_type: str, state_card: dict) -> Heard:
    if not settings.gemini_configured:
        raise GeminiNotConfigured()
    if len(audio) < MIN_AUDIO_BYTES:
        raise GeminiHeardError("clip_too_short")
    if len(audio) > MAX_AUDIO_BYTES:
        raise GeminiHeardError("clip_too_long")

    from google.genai import types

    mime = normalize_mime(mime_type)
    client = _client()
    started = time.perf_counter()
    state_card = dict(state_card)
    # The card's language only biased short clips ("in two days" came back as Hindi in a Hindi session).
    # The server keeps the conversation's language for a lone yes/no, so the model never needs it.
    state_card.pop("language", None)
    contents = [
        types.Content(
            role="user",
            parts=[
                types.Part.from_text(text=json.dumps(state_card, separators=(",", ":"))),
                types.Part.from_bytes(data=audio, mime_type=mime),
            ],
        )
    ]
    def make(thinking: bool):
        extra = {"thinking_config": types.ThinkingConfig(thinking_budget=settings.gemini_thinking_budget)} if thinking else {}
        return types.GenerateContentConfig(
            system_instruction=HEAR_INSTRUCTION,
            temperature=0.2,
            max_output_tokens=400,
            response_mime_type="application/json",
            **extra,
        )

    def call() -> str:
        global _NO_THINKING_CONTROL
        try:
            reply = client.models.generate_content(model=settings.gemini_model, contents=contents, config=make(not _NO_THINKING_CONTROL))
        except Exception as error:
            if _NO_THINKING_CONTROL or "thinking" not in str(error).lower() and "INVALID_ARGUMENT" not in str(error):
                raise
            _NO_THINKING_CONTROL = True  # this model has no thinking budget; stop sending one
            reply = client.models.generate_content(model=settings.gemini_model, contents=contents, config=make(False))
        return (reply.text or "").strip()

    text = _hedged(call)
    try:
        heard = parse_heard(text)
    except GeminiHeardError:
        log_event(logger, "gemini.retry_bad_json")
        text = _hedged(call)  # one more try before giving up
        heard = parse_heard(text)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    log_event(
        logger,
        "gemini.heard",
        elapsed_ms=elapsed_ms,
        mime=mime,
        audio_bytes=len(audio),
        kind=heard.kind,
        language=heard.language,
        model=settings.gemini_model,
    )
    return heard
