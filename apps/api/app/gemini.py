"""Gemini hears one clip and returns structured slots. It never returns a price."""

import json
import logging
import time
from typing import Literal

from pydantic import BaseModel, ValidationError

from .config import settings
from .logging_config import log_event
from .prompt import HEAR_INSTRUCTION

logger = logging.getLogger("app.gemini")

MAX_AUDIO_BYTES = 2_000_000
MIN_AUDIO_BYTES = 800


class GeminiNotConfigured(RuntimeError):
    """The API key is missing. The text path can still run."""


class GeminiHeardError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Heard(BaseModel):
    transcript: str = ""
    kind: Literal["slots", "yes", "no", "unclear"] = "unclear"
    product_text: str | None = None
    qty: float | None = None
    unit: Literal["kg", "l", "pc"] | None = None
    days: Literal[1, 2, 4] | None = None
    language: Literal["en", "hi", "ta"] = "en"


def parse_heard(raw: str | dict) -> Heard:
    data = json.loads(raw) if isinstance(raw, str) else dict(raw)
    kind = data.get("kind")
    if kind not in ("slots", "yes", "no", "unclear"):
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
    language = data.get("language") if data.get("language") in ("en", "hi", "ta") else "en"
    transcript = str(data.get("transcript") or "").strip()[:500]
    try:
        return Heard(
            transcript=transcript,
            kind=kind,
            product_text=product,
            qty=qty,
            unit=unit,
            days=days,
            language=language,
        )
    except ValidationError as exc:
        raise GeminiHeardError("bad_json") from exc


def normalize_mime(mime_type: str) -> str:
    base = (mime_type or "audio/webm").split(";", 1)[0].strip().lower()
    if base in ("audio/webm", "audio/mp4", "audio/wav", "audio/mpeg"):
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
