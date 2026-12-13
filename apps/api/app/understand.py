"""Temporary text understanding so the two yeses run before Gemini is wired.

Rahul replaces this with gemini.py. The microphone will send audio there.
A yes word must not wipe the slots. The last quantity in the clip wins.
"""

import re

from .contract import Slots

YES_WORDS = (
    "हाँ", "हां", "जी हाँ", "जी हां", "ठीक है", "सही है", "सही", "ठीक", "ओके", "ಹೌದು", "అవును", "ஆமாம்", "ஆமா", "சரி", "ശരി", "બરાબર", "হ্যাঁ", "ਹਾਂ", "ହଁ", "جی ہاں", "ہاں",
    "yes",
    "yeah",
    "yep",
    "ok",
    "okay",
    "confirm",
    "confirmed",
    "alright",
    "done",
    "correct",
    "haan",
    "haanji",
    "theek",
    "theek hai",
    "sahi",
    "sahi hai",
    "ji haan",
    "saari",
    "sari",
    "seri",
    "sariya",
    "aama",
    "aamam",
    "houdu",
    "howdu",
    "avunu",
    "sare",
    "athe",
    "sheri",
    "shari",
    "barobar",
    "barabar",
    "barabar hai",
    "saru",
    "haa",
    "hoy",
    "hyan",
    "hunchha",
    "சரி",
    "ஆமா",
    "બરાબર",
    "હા",
    "ಹೌದು",
    "ಸರಿ",
    "అవును",
    "సరే",
    "ശരി",
    "അതെ",
    "बरोबर",
    "होय",
    "হ্যাঁ",
    "ਹਾਂ",
    "ହଁ",
    "ہاں",
    "ठिक",
)
NO_WORDS = (
    "नहीं", "नही", "ಇಲ್ಲ", "లేదు", "இல்லை", "ഇല്ല", "ਨਹੀਂ", "نہیں",
    "no",
    "nahi",
    "nahin",
    "cancel",
    "வேண்டாம்",
    "vendaam",
    "vendam",
    "nathi",
    "beda",
    "vaddu",
    "nako",
    "nuhen",
)
TAMIL_ACK = (
    "saari",
    "sari",
    "seri",
    "sariya",
    "aama",
    "aamam",
    "thirumba",
    "puriyala",
    "enna sonne",
    "திரும்ப",
    "வேண்டாம்",
    "vendaam",
    "vendam",
)
HINDI_ACK = (
    "haan",
    "haanji",
    "theek",
    "theek hai",
    "sahi",
    "sahi hai",
    "ji haan",
    "phir se",
    "fir se",
    "dobara",
    "sunao",
    "kya bola",
    "samajh nahi",
    "samajh nahin",
    "nahi samjha",
    "nahi",
    "nahin",
)
ACKS = (
    ("ta", TAMIL_ACK),
    ("kn", ("houdu", "howdu", "ಹೌದು")),
    ("te", ("avunu", "అవును")),
    ("ml", ("athe", "sheri", "ശരി")),
    ("gu", ("saru", "haa", "બરાબર", "હા")),
    ("mr", ("hoy", "होय", "बरोबर")),
    ("bn", ("hyan", "হ্যাঁ")),
    ("ne", ("hunchha",)),
    ("hi", HINDI_ACK),
)
REPEAT_WORDS = (
    "repeat",
    "again",
    "pardon",
    "once more",
    "say again",
    "phir se",
    "fir se",
    "dobara",
    "sunao",
    "kya bola",
    "samajh nahi",
    "samajh nahin",
    "nahi samjha",
    "didn't understand",
    "did not understand",
    "thirumba",
    "puriyala",
    "enna sonne",
    "திரும்ப",
    "fari thi",
    "matte helu",
    "malli cheppu",
    "veendum",
    "punha",
    "abar bolo",
)

PRODUCTS = (
    ("चावल", "rice"),
    ("chawal", "rice"),
    ("அரிசி", "rice"),
    ("arisi", "rice"),
    ("rice", "rice"),
    ("दाल", "dal"),
    ("பருப்பு", "dal"),
    ("paruppu", "dal"),
    ("dal", "dal"),
    ("तेल", "oil"),
    ("எண்ணெய்", "oil"),
    ("ennai", "oil"),
    ("oil", "oil"),
    ("tel", "oil"),
    ("साबुन", "soap"),
    ("சோப்பு", "soap"),
    ("sabun", "soap"),
    ("soap", "soap"),
    ("ચોખા", "rice"),
    ("chokha", "rice"),
    ("choka", "rice"),
    ("chokhaa", "rice"),
    ("ಅಕ್ಕಿ", "rice"),
    ("akki", "rice"),
    ("బియ్యం", "rice"),
    ("biyyam", "rice"),
    ("അരി", "rice"),
    ("तांदूळ", "rice"),
    ("tandul", "rice"),
    ("চাল", "rice"),
    ("চাউল", "rice"),
    ("chal", "rice"),
    ("ਚੌਲ", "rice"),
    ("ଚାଉଳ", "rice"),
    ("chaula", "rice"),
    ("چاول", "rice"),
    ("चामल", "rice"),
    ("chamal", "rice"),
    ("દાળ", "dal"),
    ("ಬೇಳೆ", "dal"),
    ("bele", "dal"),
    ("పప్పు", "dal"),
    ("pappu", "dal"),
    ("പരിപ്പ്", "dal"),
    ("parippu", "dal"),
    ("डाळ", "dal"),
    ("ডাল", "dal"),
    ("দাইল", "dal"),
    ("ਦਾਲ", "dal"),
    ("ଡାଲି", "dal"),
    ("dali", "dal"),
    ("دال", "dal"),
    ("તેલ", "oil"),
    ("ಎಣ್ಣೆ", "oil"),
    ("enne", "oil"),
    ("నూనె", "oil"),
    ("noone", "oil"),
    ("എണ്ണ", "oil"),
    ("तेल", "oil"),
    ("তেল", "oil"),
    ("ਤੇਲ", "oil"),
    ("ତେଲ", "oil"),
    ("تیل", "oil"),
    ("સાબુ", "soap"),
    ("ಸಾಬೂನು", "soap"),
    ("సబ్బు", "soap"),
    ("sabbu", "soap"),
    ("സോപ്പ്", "soap"),
    ("साबण", "soap"),
    ("সাবান", "soap"),
    ("চাবোন", "soap"),
    ("ਸਾਬਣ", "soap"),
    ("ସାବୁନ", "soap"),
    ("صابن", "soap"),
)
CANON_UNIT = {"rice": "kg", "dal": "kg", "oil": "l", "soap": "pc"}

# Longer words first so "dina" wins over "din" and "divasat" wins over "divas".
DAY_UNIT = (
    "days|day|divasat|divasam|divas|dinas|dinam|dina|din|naal|rojulu|roju|"
    "\u0aa6\u0abf\u0ab5\u0ab8|"
    "\u0ca6\u0cbf\u0ca8\u0ca6\u0cb2\u0ccd\u0cb2\u0cbf|\u0ca6\u0cbf\u0ca8|"
    "\u0c30\u0c4b\u0c1c\u0c41\u0c32\u0c4d\u0c32\u0c4b|\u0c30\u0c4b\u0c1c\u0c41\u0c32\u0c41|\u0c30\u0c4b\u0c1c\u0c41|"
    "\u0d26\u0d3f\u0d35\u0d38\u0d24\u0d4d\u0d24\u0d3f\u0d7d|\u0d26\u0d3f\u0d35\u0d38\u0d02|"
    "\u0926\u093f\u0935\u0938\u093e\u0902\u0924|\u0926\u093f\u0935\u0938|\u0926\u093f\u0928\u092e\u093e|\u0926\u093f\u0928|"
    "\u09a6\u09bf\u09a8\u09c7|\u09a6\u09bf\u09a8\u09a4|\u09a6\u09bf\u09a8|\u0a26\u0a3f\u0a28\u0a3e\u0a02|\u0a26\u0a3f\u0a28|\u0b26\u0b3f\u0b28\u0b30\u0b47|\u0b26\u0b3f\u0b28|\u0ba8\u0bbe\u0bb3\u0bbf\u0bb2\u0bcd|\u0ba8\u0bbe\u0bb3\u0bcd|\u062f\u0646"
)

TOMORROW = (
    "kaale",
    "naalaikku",
    "naalaiku",
    "naalai",
    "naale",
    "repu",
    "udya",
    "tomorrow",
    "kal",
    "நாளைக்கு",
    "நாளை",
    "ನಾಳೆ",
    "రేపు",
    "നാളെ",
    "કાલે",
    "उद्या",
    "कल",
    "কাল",
    "କାଲି",
)
_ALIASES = {
    "english": "en",
    "hindi": "hi",
    "hinglish": "hi",
    "tamil": "ta",
    "telugu": "te",
    "kannada": "kn",
    "kannad": "kn",
    "kannda": "kn",
    "malayalam": "ml",
    "gujarati": "gu",
    "gujrati": "gu",
    "marathi": "mr",
    "bengali": "bn",
    "bangla": "bn",
    "assamese": "as",
    "punjabi": "pa",
    "panjabi": "pa",
    "odia": "or",
    "oriya": "or",
    "urdu": "ur",
    "nepali": "ne",
    "konkani": "kok",
    "sindhi": "sd",
    "sanskrit": "sa",
    "kashmiri": "ks",
    "maithili": "mai",
    "dogri": "doi",
    "bodo": "brx",
    "santali": "sat",
    "manipuri": "mni",
    "meitei": "mni",
}
_CUES = (
    ("ta", ("venum", "vendum", "arisi", "naalai", "naalaikku", "naalaiku", "ennai", "paruppu")),
    ("kn", ("akki", "beku", "houdu", "howdu", "nanage", "naale", "dina")),
    ("te", ("biyyam", "pappu", "kavali", "avunu", "repu", "rojulu", "roju")),
    ("ml", ("parippu", "venam", "sheri", "divasam")),
    ("gu", ("chokha", "chokhaa", "joie", "joye", "joyiye", "mane", "kaale")),
    ("mr", ("tandul", "pahije", "udya", "divasat", "तांदूळ")),
    ("as", ("lagibo", "চাউল")),
    ("bn", ("lagbe",)),
    ("pa", ("chahidi", "mainu")),
    ("or", ("chaula", "darkar")),
    ("ne", ("chahinchha", "chamal", "चामल")),
    ("hi", ("mujhe", "chahiye", "chaiye", "nahi", "nahin", "kar do", "chawal", "din mein", "din me", "do din", "char din", "ek din", "teen din", "suniye", "kal", "bhejo", "bhej do", "kitne")),
    ("en", ("want", "need", "within")),
)
_UNIQUE_SCRIPTS = (
    (re.compile(r"[\u0A80-\u0AFF]"), "gu"),
    (re.compile(r"[\u0C80-\u0CFF]"), "kn"),
    (re.compile(r"[\u0C00-\u0C7F]"), "te"),
    (re.compile(r"[\u0D00-\u0D7F]"), "ml"),
    (re.compile(r"[\u0B80-\u0BFF]"), "ta"),
    (re.compile(r"[\u0B00-\u0B7F]"), "or"),
    (re.compile(r"[\u0A00-\u0A7F]"), "pa"),
    (re.compile(r"[\uABC0-\uABFF]"), "mni"),
    (re.compile(r"[\u1C50-\u1C7F]"), "sat"),
)
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_BENGALI = re.compile(r"[\u0980-\u09FF]")
_ARABIC = re.compile(r"[\u0600-\u06FF]")
_DEVA_SPECIFIC = {"mr", "ne", "sa", "kok", "mai", "doi"}
_DEVA_ALL = _DEVA_SPECIFIC | {"hi"}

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


def _contains(lowered: str, words: tuple[str, ...]) -> bool:
    for word in words:
        if any(ord(ch) > 127 for ch in word):
            if word in lowered:
                return True
            continue
        if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", lowered):
            return True
    return False


def _has_token(text: str, word: str) -> bool:
    return _contains(text, (word,))


def _mentions_day(lowered: str) -> bool:
    if re.search(rf"(?<!\w)(?:[124]|ek)\s*(?:{DAY_UNIT})(?!\w)", lowered):
        return True
    return any(_has_token(lowered, word) for word in TOMORROW)


def _orderish(lowered: str) -> bool:
    return bool(re.search(r"\d", lowered)) or any(_has_token(lowered, word) for word, _ in PRODUCTS) or _mentions_day(lowered)


def normalize_language(code: str | None, fallback: str = "en") -> str:
    def one(value: str | None) -> str | None:
        if value is None or str(value).strip() == "":
            return None
        raw = str(value).strip().lower().replace("_", "-")
        if raw in _ALIASES:
            return _ALIASES[raw]
        primary = raw.split("-", 1)[0]
        if primary in _ALIASES and re.fullmatch(r"[a-z]{2,8}(-[a-z0-9]{2,8})+", raw):
            return _ALIASES[primary]
        if re.fullmatch(r"[a-z]{2,3}", raw):
            return raw
        if re.fullmatch(r"[a-z]{2,3}(-[a-z0-9]{2,8})+", raw):
            return primary
        return None

    return one(code) or one(fallback) or "en"


def _lexical(lowered: str) -> str | None:
    for code, words in _CUES:
        if _contains(lowered, words):
            return code
    return None


def _script(text: str) -> str | None:
    for pattern, code in _UNIQUE_SCRIPTS:
        if pattern.search(text):
            return code
    if _DEVANAGARI.search(text):
        return "deva"
    if _BENGALI.search(text):
        return "beng"
    if _ARABIC.search(text):
        return "arab"
    return None


def classify(text: str) -> str:
    lowered = text.strip().lower()
    if _orderish(lowered):
        return "slots"
    if _contains(lowered, REPEAT_WORDS):
        return "repeat"
    if _contains(lowered, NO_WORDS):
        return "no"
    if _contains(lowered, YES_WORDS):
        return "yes"
    return "unclear"


def detect_language(text: str, current: str = "en") -> str:
    current = normalize_language(current, "en")
    lowered = text.strip().lower()
    family = _script(text)
    lexical = _lexical(lowered)
    if family == "deva":
        if lexical in _DEVA_SPECIFIC:
            return lexical
        if current in _DEVA_ALL:
            return current
        return "hi"
    if family == "beng":
        if lexical == "as":
            return "as"
        if current == "as":
            return current
        return "bn"
    if family == "arab":
        if current in ("ur", "sd", "ks"):
            return current
        return "ur"
    if family:
        return family
    if lexical:
        return lexical
    if not _orderish(lowered) and (
        _contains(lowered, YES_WORDS) or _contains(lowered, NO_WORDS) or _contains(lowered, REPEAT_WORDS)
    ):
        if current != "en":
            return current
        for code, words in ACKS:
            if _contains(lowered, words):
                return code
        return "en"
    return current


PRODUCT_INDEX = {word.lower(): canonical for word, canonical in PRODUCTS}
_SPLIT = re.compile(r"[\s,.;:!?।|/()\-]+")


def canonical_product(name: str) -> str | None:
    """Word to rice/dal/oil/soap. A hash lookup first; the list scan only runs for odd compound words."""
    cleaned = (name or "").strip().lower()
    hit = PRODUCT_INDEX.get(cleaned)
    if hit:
        return hit
    for token in _SPLIT.split(cleaned):
        hit = PRODUCT_INDEX.get(token)
        if hit:
            return hit
    for word, canonical in PRODUCTS:
        if _has_token(cleaned, word):
            return canonical
    return None


def language_from_clip(transcript: str, model_language: str, session_language: str = "en") -> str:
    """The language of THIS clip. The session language is used only for a lone yes/no/repeat word.

    The old code fell back to the session language whenever the model said "en" and no cue matched,
    so one Kannada turn made every later Romanised Hindi clip reply in Kannada.
    """
    session_language = normalize_language(session_language, "en")
    model_language = normalize_language(model_language, "en")
    text = transcript or ""
    lowered = text.strip().lower()
    family = _script(text)
    if family and family not in ("deva", "beng", "arab"):
        return family  # Gujarati, Kannada, Tamil, ... each have their own script
    if family:  # Devanagari, Bengali and Arabic scripts are shared by several languages
        if model_language != "en":
            return detect_language(text, model_language)  # the model heard Hindi, Marathi, Bengali, Urdu, ...
        # The model heard English but wrote it in Devanagari ("in two days" as "इन टू डेज़"). Believe the ears,
        # unless it is a lone yes/no word, which keeps the conversation's language.
        if not _orderish(lowered) and (
            _contains(lowered, YES_WORDS) or _contains(lowered, NO_WORDS) or _contains(lowered, REPEAT_WORDS)
        ):
            return detect_language(text, session_language)
        return "en"
    if model_language != "en":
        return model_language  # Latin letters but the model heard another language (Romanised Hindi, etc.)
    cue = _lexical(lowered)
    if cue:
        return cue
    if not _orderish(lowered) and (
        _contains(lowered, YES_WORDS) or _contains(lowered, NO_WORDS) or _contains(lowered, REPEAT_WORDS)
    ):
        # A lone "haan" or "yes". Keep the conversation's language unless the word belongs to another one.
        owners = [code for code, words in ACKS if _contains(lowered, words)]
        if not owners or session_language in owners:
            return session_language
        return owners[0]
    return "en"


# Spoken day counts. Only 1, 2 and 4 days exist. "be" and "do" are common English words,
# so a number word counts only when it sits right next to a day word.
NUMBER_WORDS = {
    **dict.fromkeys(("ek", "ondu", "ondhu", "onnu", "oru", "okati", "oka", "one", "एक", "ಒಂದು", "ஒன்று", "ஒரு", "ఒకటి", "ఒక", "ഒന്ന്", "ഒരു", "એક", "এক", "ਇੱਕ", "ଏକ", "ایک"), 1),
    **dict.fromkeys(("do", "don", "be", "eradu", "rendu", "randu", "irandu", "two", "दो", "दोन", "ಎರಡು", "இரண்டு", "ரெண்டு", "రెండు", "രണ്ട്", "બે", "দুই", "ਦੋ", "ଦୁଇ", "دو"), 2),
    **dict.fromkeys(("char", "chaar", "chara", "nalku", "naalku", "nalugu", "naangu", "naalu", "nalu", "four", "चार", "ಚಾರ್", "ನಾಲ್ಕು", "நான்கு", "நாலு", "నాలుగు", "നാല്", "ચાર", "চার", "ਚਾਰ", "ଚାରି", "چار"), 4),
}
_DAY_PREFIXES = (
    "din", "dina", "divas", "divasa", "divasam", "naal", "roju", "day", "dinam", "दिन", "दिवस", "ದಿನ", "நாள்", "நாளில்", "రోజు", "ദിവസ", "દિવસ", "দিন", "ਦਿਨ", "ଦିନ", "دن",
)
_WORD_SPLIT = re.compile(r"[\s,.;:!?।|/()\-]+")


def days_from_words(text: str) -> int | None:
    """1, 2 or 4 from "ondu dina", "char din me", "एक दिन में", "in one day". None if there is none."""
    tokens = [token for token in _WORD_SPLIT.split((text or "").strip().lower()) if token]
    for index, token in enumerate(tokens):
        if not token.startswith(_DAY_PREFIXES):
            continue
        for near in (tokens[index - 1] if index else None, tokens[index + 1] if index + 1 < len(tokens) else None):
            if near and near in NUMBER_WORDS:
                return NUMBER_WORDS[near]
            if near in ("1", "2", "4"):
                return int(near)
    return None


def read_slots(text: str, current: Slots) -> Slots:
    lowered = text.strip().lower()
    lines = _lines_from_text(lowered, current)
    days = current.days
    if any(_has_token(lowered, word) for word in TOMORROW):
        days = 1
    ranged = re.search(rf"(?<!\w)([124])\s*-\s*\d+\s*(?:{DAY_UNIT})(?!\w)", lowered)
    if ranged:
        days = int(ranged.group(1))  # type: ignore[assignment]
    else:
        day_match = re.search(rf"(?<!\w)([124])\s*(?:{DAY_UNIT})(?!\w)", lowered)
        if day_match:
            days = int(day_match.group(1))  # type: ignore[assignment]
        elif re.search(r"(?<!\w)ek(?!\w)", lowered) and re.search(rf"(?<!\w)(?:{DAY_UNIT})(?!\w)", lowered):
            days = 1
        else:
            spoken = days_from_words(lowered)
            if spoken:
                days = spoken  # type: ignore[assignment]
    note = current.note
    noted = re.search(r"\b(?:note|pack|please|also)\b[:,\s]+(.+)$", text.strip(), re.IGNORECASE)
    if noted and not re.search(r"\d", noted.group(1)):
        note = noted.group(1).strip()[:240]
    first = lines[0] if lines else None
    return Slots(
        product_text=None if first is None else first.product_text,
        qty=None if first is None else first.qty,
        unit=None if first is None else first.unit,
        days=days,  # type: ignore[arg-type]
        lines=lines,
        note=note,
    )


def _lines_from_text(lowered: str, current: Slots) -> list:
    from .contract import Line

    chunks = re.split(r",|\band\b|\baur\b|\bane\b", lowered)
    found: list[Line] = []
    for chunk in chunks:
        if re.search(r"\bday", chunk) and not any(_has_token(chunk, word) for word, _ in PRODUCTS):
            continue
        product = None
        for word, canonical in PRODUCTS:
            if _has_token(chunk, word):
                product = canonical
        qty_hits = list(re.finditer(r"(\d+(?:\.\d+)?)\s*(kg|kilo|l|ltr|litre|liter|pc|piece|pieces)\b", chunk))
        if product and qty_hits:
            match = qty_hits[-1]
            unit = CANON_UNIT.get(product, UNIT_WORDS[match.group(2)])
            found.append(Line(product_text=product, qty=float(match.group(1)), unit=unit))  # type: ignore[arg-type]
        elif product and re.search(r"(?<!\w)(kg|kilo|litre|liter|piece|pieces)(?!\w)", chunk):
            unit_word = re.search(r"(?<!\w)(kg|kilo|litre|liter|piece|pieces)(?!\w)", chunk).group(1)
            found.append(Line(product_text=product, qty=1, unit=CANON_UNIT.get(product, UNIT_WORDS[unit_word])))  # type: ignore[arg-type]
    if found:
        latest: dict[str, Line] = {line.product_text: line for line in current.lines} if len(found) == 1 else {}
        for line in found:
            latest[line.product_text] = line
        return list(latest.values())
    if current.lines and re.search(r"\b(\d+(?:\.\d+)?)\b", lowered) and any(
        word in lowered for word in ("kg", "kilo", "litre", "liter", "piece", "make it", "kar do")
    ):
        bare = re.findall(r"\b(\d+(?:\.\d+)?)\b", lowered)
        qty = float(bare[-1])
        first = current.lines[0]
        return [Line(product_text=first.product_text, qty=qty, unit=first.unit)]
    return list(current.lines)
