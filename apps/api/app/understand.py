"""Temporary text understanding so the two yeses run before Gemini is wired.

Rahul replaces this with gemini.py. The microphone will send audio there.
A yes word must not wipe the slots. The last quantity in the clip wins.
"""

import re

from .contract import Slots

YES_WORDS = ("yes", "haan", "confirm", "theek hai", "சரி", "ஆமா")
NO_WORDS = ("no", "nahi", "cancel", "வேண்டாம்")

PRODUCTS = (
    ("rice", "rice"),
    ("chawal", "rice"),
    ("arisi", "rice"),
    ("அரிசி", "rice"),
    ("dal", "dal"),
    ("oil", "oil"),
    ("soap", "soap"),
)

UNIT_WORDS = {
    "kg": "kg",
    "kilo": "kg",
    "l": "l",
    "ltr": "l",
    "litre": "l",
    "liter": "l",
    "pc": "pc",
    "piece": "pc",
    "pieces": "pc",
}


def classify(text: str) -> str:
    lowered = text.strip().lower()
    has_order = bool(re.search(r"\d", lowered)) or any(word in lowered for word, _ in PRODUCTS)
    if has_order:
        return "slots"
    if any(word in lowered for word in NO_WORDS):
        return "no"
    if any(word in lowered for word in YES_WORDS):
        return "yes"
    return "unclear"


def detect_language(text: str, current: str = "en") -> str:
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    lowered = text.strip().lower()
    if any(word in lowered for word in ("venum", "vendum", "arisi", "naalai", "naalaikku", "seri", "aama")):
        return "ta"
    if any(word in lowered for word in ("mujhe", "chahiye", "haan", "nahi", "nahin", "kar do", "kal", "theek", "chawal")):
        return "hi"
    if any(word in lowered for word in ("want", "need", "confirm", "yes", "please", "within", "days", "rice", "order")):
        return "en"
    return current if current in ("en", "hi", "ta") else "en"


def read_slots(text: str, current: Slots) -> Slots:
    lowered = text.strip().lower()
    product = current.product_text
    for word, canonical in PRODUCTS:
        if word in lowered:
            product = canonical
    qty = current.qty
    unit = current.unit
    found = list(re.finditer(r"(\d+(?:\.\d+)?)\s*(kg|kilo|l|ltr|litre|liter|pc|piece|pieces)\b", lowered))
    if found:
        match = found[-1]
        qty = float(match.group(1))
        unit = UNIT_WORDS[match.group(2)]
    else:
        bare = re.search(r"\b(\d+(?:\.\d+)?)\b", lowered)
        if bare and any(word in lowered for word in ("kg", "kilo", "litre", "liter", "piece", "make it", "kar do")):
            qty = float(bare.group(1))
    days = current.days
    if any(word in lowered for word in ("kal", "tomorrow", "naalai", "naalaikku", "நாளை", "நாளைக்கு")):
        days = 1
    day_match = re.search(r"\b([124])\s*day", lowered)
    if day_match:
        days = int(day_match.group(1))  # type: ignore[assignment]
    return Slots(product_text=product, qty=qty, unit=unit, days=days)  # type: ignore[arg-type]
