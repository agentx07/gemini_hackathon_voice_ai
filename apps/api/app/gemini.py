"""Gemini hears one clip and returns structured slots. It never returns a price."""

import json
import logging
import time
from typing import Literal

from pydantic import BaseModel, ValidationError

from .config import settings
from .logging_config import log_event
from .prompt import HEAR_INSTRUCTION
from .understand import normalize_language

logger = logging.getLogger("app.gemini")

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
    kind: Literal["slots", "yes", "no", "repeat", "unclear"] = "unclear"
    product_text: str | None = None
    qty: float | None = None
    unit: Literal["kg", "l", "pc"] | None = None
    days: Literal[1, 2, 4] | None = None
    language: str = "en"
    items: list[HeardItem] = []
    note: str = ""


def parse_heard(raw: str | dict) -> Heard:
    data = json.loads(raw) if isinstance(raw, str) else dict(raw)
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

    from google import genai
    from google.genai import types

    mime = normalize_mime(mime_type)
    client = genai.Client(api_key=settings.gemini_api_key)
    started = time.perf_counter()
    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=[
            types.Content(
                role="user",
                parts=[
                    types.Part.from_text(text=json.dumps(state_card)),
                    types.Part.from_bytes(data=audio, mime_type=mime),
                ],
            )
        ],
        config=types.GenerateContentConfig(
            system_instruction=HEAR_INSTRUCTION,
            temperature=0.2,
            max_output_tokens=300,
            response_mime_type="application/json",
        ),
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    text = (response.text or "").strip()
    heard = parse_heard(text)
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
