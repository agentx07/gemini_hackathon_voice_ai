"""Live check across languages, with and without a mid-sentence switch. Needs a Gemini key.

The clips are made by Gemini TTS (10 requests a minute on Tier 1), so the test spaces its calls out.
Run by hand:  python -m pytest test_languages_live.py -q -s
Order facts (product, quantity, day) must be right in every case. The language label must be right
everywhere except Gujarati, which the model still sometimes calls Hindi or Marathi.
"""

import io
import time
import wave

import pytest

from app import voice
from app.gemini import hear
from app.understand import canonical_product

pytestmark = pytest.mark.skipif(not voice.gemini_voice_ready(), reason="no Gemini key")

CARD = {"phase": "collecting", "slots": {}, "order_code": None, "shop_code": "anna-nagar", "language": "en"}

# text, product, qty, days, language the reply must follow (None = only check the order)
CASES = [
    ("I want ten kilo rice, நாளைக்கு அனுப்புங்க.", "rice", 10, 1, "ta"),
    ("Five kilo dal kavali, రేపు పంపండి.", "dal", 5, 1, "te"),
    ("Mala 10 kilo tandul pahije, udya pathva please.", "rice", 10, 1, "mr"),
    ("எனக்கு பத்து கிலோ அரிசி வேணும், நாளைக்கு அனுப்புங்க.", "rice", 10, 1, "ta"),
    ("मुझे दस किलो चावल चाहिए, कल भेज दीजिए।", "rice", 10, 1, "hi"),
    ("ನನಗೆ ಹತ್ತು ಕಿಲೋ ಅಕ್ಕಿ ಬೇಕು, ನಾಳೆ ಕಳಿಸಿ.", "rice", 10, 1, "kn"),
    ("મને બે લિટર તેલ જોઈએ, બે દિવસમાં.", "oil", 2, 2, None),  # Gujarati: order only
    ("I need two litre oil, અને કાલે મોકલજો.", "oil", 2, None, None),  # Gujarati mix: product and quantity only
]


def _wav(text: str) -> bytes:
    pcm = b"".join(voice.stream_pcm(text, "en"))
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(voice.SAMPLE_RATE)
        w.writeframes(pcm)
    return out.getvalue()


@pytest.mark.parametrize("text,product,qty,days,language", CASES)
def test_order_and_language_survive(text, product, qty, days, language):
    time.sleep(7)  # stay under the TTS per-minute cap
    voice._PCM_CACHE.clear()
    heard = hear(_wav(text), "audio/wav", CARD)
    got = {(canonical_product(i.product_text), i.qty) for i in heard.items}
    print(f"{heard.language:3} {sorted(got)} days={heard.days} '{heard.transcript}' | {heard.english}")
    assert (product, float(qty)) in got
    if days is not None:
        assert heard.days == days
    if language is not None:
        assert heard.language == language
