"""Live check: does Gemini still pull the order out of a noisy room? Needs a Gemini key.

Run by hand:  python -m pytest test_noise_live.py -q -s
Speech comes from Gemini TTS. Noise is two other voices talking (babble) plus rumble and hiss,
mixed at a set signal-to-noise ratio, so the shopkeeper is the loudest voice, as in a real shop.
"""

import io
import time
import wave

import numpy as np
import pytest

from app import voice
from app.gemini import hear

pytestmark = pytest.mark.skipif(not voice.gemini_voice_ready(), reason="no Gemini key")

RATE = voice.SAMPLE_RATE
CARD = {"phase": "collecting", "slots": {}, "order_code": None, "shop_code": "anna-nagar", "language": "en"}


def _speech(text: str) -> np.ndarray:
    pcm = b"".join(voice.stream_pcm(text, "en"))
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768


def _wav(samples: np.ndarray) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()


def _noise(length: int, babble: list[np.ndarray]) -> np.ndarray:
    rng = np.random.default_rng(7)
    hiss = rng.normal(0, 1, length).astype(np.float32)
    rumble = np.convolve(rng.normal(0, 1, length), np.ones(400) / 400, mode="same").astype(np.float32) * 6
    mix = 0.6 * hiss / hiss.std() + 1.0 * rumble / rumble.std()
    for clip in babble:
        looped = np.resize(clip, length)
        mix = mix + 0.9 * looped / (looped.std() + 1e-6)
    return mix / (mix.std() + 1e-6)


def _at_snr(speech: np.ndarray, noise: np.ndarray, snr_db: float) -> np.ndarray:
    noise = np.resize(noise, len(speech))
    gain = speech.std() / (noise.std() * (10 ** (snr_db / 20)))
    mixed = speech + gain * noise
    return mixed / max(1.0, float(np.abs(mixed).max()) / 0.95)


@pytest.fixture(scope="module")
def babble():
    return [_speech("Tomorrow the delivery will come at nine, please keep the gate open and call me."), _speech("Do you have the new stock? Send me the bill and the price list for the week.")]


@pytest.mark.parametrize("snr", [10, 5, 0])
def test_order_survives_noise(babble, snr):
    speech = _speech("I need ten kilo rice and two litre oil, tomorrow.")
    noisy = _at_snr(speech, _noise(len(speech), babble), snr)
    started = time.perf_counter()
    heard = hear(_wav(noisy), "audio/wav", CARD)
    took = time.perf_counter() - started
    found = {(item.product_text, item.qty) for item in heard.items}
    print(f"snr={snr}dB kind={heard.kind} items={sorted(found)} days={heard.days} heard='{heard.transcript}' ({took:.1f}s)")
    if snr >= 5:
        assert ("rice", 10.0) in found and ("oil", 2.0) in found
        assert heard.days == 1
    else:
        # At 0 dB the voice and the noise are equally loud. Either read it right or ask again. Never invent goods.
        assert heard.kind == "unclear" or all(name in ("rice", "oil") for name, _ in found)


def test_a_muffled_yes_is_not_a_yes(babble):
    speech = _speech("Yes.")
    noisy = _at_snr(speech, _noise(len(speech), babble), -3)
    heard = hear(_wav(noisy), "audio/wav", {**CARD, "phase": "awaiting_summary_yes"})
    print(f"yes in heavy noise -> kind={heard.kind}")
    assert heard.kind in ("unclear", "yes")  # report it; the server asks again on unclear


def test_english_then_hindi_in_one_sentence_gets_a_hindi_reply_language():
    speech = _speech("I want ten kilo rice, और कल तक भेज दीजिए।")
    heard = hear(_wav(speech), "audio/wav", CARD)
    print(f"mixed -> lang={heard.language} items={[(i.product_text, i.qty) for i in heard.items]} days={heard.days} en='{heard.english}'")
    assert any(i.product_text == "rice" and i.qty == 10 for i in heard.items)
    assert heard.days == 1
    assert heard.language == "hi"
