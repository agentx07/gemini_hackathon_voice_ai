"""One spoken reply for every browser.

Gemini TTS streams raw 24 kHz PCM, so the first words play in under a second.
edge-tts (MP3) stays as the fallback when Gemini is off, slow, or out of quota.
"""

import asyncio
import logging
import re
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Iterator
from functools import lru_cache

import edge_tts

from .config import settings
from .logging_config import log_event

logger = logging.getLogger("app.voice")

SAMPLE_RATE = 24000
MAX_CHARS = 700
CACHE_LIMIT = 128
# The lines said most often. Everything else is made when it is needed.
PREWARM_KEYS = ("ask_days", "ask_qty", "ask_product", "unheard")

VOICES = {
    "en": "en-IN-NeerjaNeural",
    "hi": "hi-IN-SwaraNeural",
    "ta": "ta-IN-PallaviNeural",
    "te": "te-IN-ShrutiNeural",
    "kn": "kn-IN-SapnaNeural",
    "ml": "ml-IN-SobhanaNeural",
    "gu": "gu-IN-DhwaniNeural",
    "mr": "mr-IN-AarohiNeural",
    "bn": "bn-IN-TanishaaNeural",
    "as": "as-IN-YashicaNeural",
    "pa": "pa-IN-VaaniNeural",
    "or": "or-IN-SubhasiniNeural",
    "ur": "ur-IN-GulNeural",
    "ne": "ne-NP-HemkalaNeural",
}

# Reply lines that repeat (asks, cancel) are kept so they play with no model call.
_PCM_CACHE: "OrderedDict[tuple[str, str], bytes]" = OrderedDict()


def voice_for(language: str) -> str:
    code = (language or "en").lower().split("-")[0]
    return VOICES.get(code, VOICES["en"])


def clean(text: str) -> str:
    return " ".join((text or "").split())[:MAX_CHARS]


def gemini_voice_ready() -> bool:
    return settings.tts_engine.lower() == "gemini" and settings.gemini_configured


# Gemini TTS has a per-minute cap (10 on Tier 1). Count our own calls so the fallback voice
# takes over at once, instead of waiting for Gemini to refuse the call.
_CALLS: deque[float] = deque()
_LIMIT_LOCK = threading.Lock()
_blocked_until = 0.0


def gemini_voice_available(reserve: int = 0) -> bool:
    """True if a Gemini TTS call fits in the budget. reserve keeps room for live replies."""
    if not gemini_voice_ready():
        return False
    now = time.monotonic()
    with _LIMIT_LOCK:
        while _CALLS and now - _CALLS[0] > 60:
            _CALLS.popleft()
        return now >= _blocked_until and len(_CALLS) + reserve < settings.gemini_tts_rpm


def _take_slot() -> None:
    now = time.monotonic()
    with _LIMIT_LOCK:
        _CALLS.append(now)


def _note_refusal(error: Exception) -> None:
    global _blocked_until
    text = str(error)
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        match = re.search(r"retryDelay'?\"?: ?'?\"?(\d+)", text)
        wait = int(match.group(1)) if match else 20
        with _LIMIT_LOCK:
            _blocked_until = time.monotonic() + wait + 1
        logger.warning("voice.gemini_rate_limited retry_in=%ss", wait)


@lru_cache(maxsize=1)
def _client():
    from google import genai

    return genai.Client(api_key=settings.gemini_api_key)


def _config():
    from google.genai import types

    return types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=settings.gemini_tts_voice)
            )
        ),
    )


MONTHS = {
    "Jan": "January", "Feb": "February", "Mar": "March", "Apr": "April", "Jun": "June", "Jul": "July",
    "Aug": "August", "Sep": "September", "Sept": "September", "Oct": "October", "Nov": "November", "Dec": "December",
}
_MONTH = re.compile(r"\b(" + "|".join(MONTHS) + r")\b\.?")
_RUPEES = re.compile(r"\bRs\.?\s*(?=\d)")


def for_speech(spoken: str) -> str:
    """Spell out what voices stumble on. The screen keeps the short form. 'Rs 1250.50' sounded like letters."""
    spoken = _RUPEES.sub("rupees ", spoken)
    return _MONTH.sub(lambda m: MONTHS[m.group(1)], spoken)


def _prompt(spoken: str, language: str) -> str:
    # Plain text only. Anything added here is read aloud by the model.
    return for_speech(spoken)


def is_cached(text: str, language: str) -> bool:
    return (language or "en", clean(text)) in _PCM_CACHE


def _chain(first, rest):
    if first is not None:
        yield first
    yield from rest


def stream_pcm(text: str, language: str) -> Iterator[bytes]:
    """Yield 16-bit mono PCM at 24 kHz as Gemini produces it. Raises if Gemini fails before any audio."""
    spoken = clean(text)
    if not spoken:
        return
    key = (language or "en", spoken)
    hit = _PCM_CACHE.get(key)
    if hit is not None:
        _PCM_CACHE.move_to_end(key)
        yield hit
        return
    started = time.perf_counter()
    first_ms: float | None = None
    parts: list[bytes] = []
    pending = b""
    _take_slot()
    try:
        stream = _client().models.generate_content_stream(
            model=settings.gemini_tts_model,
            contents=_prompt(spoken, language),
            config=_config(),
        )
        first_chunk = next(iter(stream), None)
    except Exception as error:
        _note_refusal(error)
        raise
    for chunk in _chain(first_chunk, stream):
        candidates = chunk.candidates or []
        if not candidates or not candidates[0].content or not candidates[0].content.parts:
            continue
        for part in candidates[0].content.parts:
            blob = part.inline_data
            if blob is None or not blob.data:
                continue
            if first_ms is None:
                first_ms = round((time.perf_counter() - started) * 1000, 1)
            pending += blob.data
            even = len(pending) - (len(pending) % 2)  # keep whole 16-bit samples
            if even:
                out, pending = pending[:even], pending[even:]
                parts.append(out)
                yield out
    if not parts:
        raise RuntimeError("Gemini returned no audio")
    audio = b"".join(parts)
    if len(audio) < 2_000_000:
        _PCM_CACHE[key] = audio
        while len(_PCM_CACHE) > CACHE_LIMIT:
            _PCM_CACHE.popitem(last=False)
    log_event(
        logger,
        "voice.gemini",
        first_audio_ms=first_ms,
        total_ms=round((time.perf_counter() - started) * 1000, 1),
        chars=len(spoken),
        language=language,
        model=settings.gemini_tts_model,
    )


def prewarm(languages: tuple[str, ...] = ("en", "hi", "ta")) -> int:
    """Render the lines that never change so they start instantly. Runs once in the background."""
    from .say import PHRASES

    if not gemini_voice_ready():
        return 0
    done = 0
    for language in languages:
        for key in PREWARM_KEYS:
            text = PHRASES.get(language, {}).get(key)
            if not text or "{" in text:
                continue
            # Slow and small: keep at least half the per-minute budget free for real shopkeepers.
            while not gemini_voice_available(reserve=settings.gemini_tts_rpm // 2):
                time.sleep(5)
            try:
                for _ in stream_pcm(text, language):
                    pass
                done += 1
            except Exception:
                logger.warning("voice.prewarm_failed")
                return done
    log_event(logger, "voice.prewarmed", lines=done)
    return done


async def _mp3(text: str, voice: str) -> bytes:
    communicate = edge_tts.Communicate(text, voice)  # speed is set in the browser
    parts: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            parts.append(chunk["data"])
    return b"".join(parts)


def synthesize(text: str, language: str) -> bytes:
    """MP3 fallback, and the replay path."""
    spoken = clean(text)
    if not spoken:
        return b""
    voice = voice_for(language)

    async def run() -> bytes:
        try:
            audio = await _mp3(spoken, voice)
        except Exception:
            if voice == VOICES["en"]:
                raise
            audio = await _mp3(spoken, VOICES["en"])
        return audio

    return asyncio.run(run())
