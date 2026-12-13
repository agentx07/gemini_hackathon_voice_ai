"""Gemini's JSON is parsed without calling the network."""

from app.gemini import parse_heard


def test_last_quantity_and_language_survive_and_bad_days_do_not():
    heard = parse_heard(
        {
            "transcript": "10 kg nahi 20 kg rice kal tak",
            "kind": "slots",
            "product_text": " Rice ",
            "qty": 20,
            "unit": "kg",
            "days": 3,
            "language": "hi",
            "total": 999,
        }
    )
    assert heard.product_text == "rice"
    assert heard.qty == 20
    assert heard.days is None
    assert heard.language == "hi"
    assert not hasattr(heard, "total")


def test_unclear_kind_when_the_model_invents_one():
    heard = parse_heard({"kind": "promise", "transcript": "noise"})
    assert heard.kind == "unclear"


def test_every_language_code_is_kept():
    from app.understand import detect_language, normalize_language

    assert parse_heard({"language": "gujarati", "kind": "slots"}).language == "gu"
    assert parse_heard({"language": "gujrati"}).language == "gu"
    assert parse_heard({"language": "kannada"}).language == "kn"
    assert parse_heard({"language": "kannda"}).language == "kn"
    assert parse_heard({"language": "te-IN"}).language == "te"
    assert parse_heard({"language": "ne"}).language == "ne"
    assert parse_heard({"language": "brx"}).language == "brx"
    assert parse_heard({"language": "santali"}).language == "sat"
    assert parse_heard({"language": "not-a-language"}).language == "en"
    assert normalize_language("or") == "or"
    assert detect_language("10 kg ચોખા", "en") == "gu"
    assert detect_language("10 kg ಅಕ್ಕಿ", "en") == "kn"
    assert detect_language("10 kg బియ్యం", "en") == "te"
    assert detect_language("10 kg അരി", "en") == "ml"
    assert detect_language("10 kg ਚੌਲ", "en") == "pa"
    assert detect_language("10 kg ଚାଉଳ", "en") == "or"
    assert detect_language("10 kg چاول", "en") == "ur"
    assert detect_language("10 kg तांदूळ", "en") == "mr"
    assert detect_language("10 kg चामल", "en") == "ne"
    assert detect_language("10 kg চাউল", "en") == "as"
    assert detect_language("10 kg চাল", "en") == "bn"
    assert detect_language("\u1c5a", "en") == "sat"
    assert detect_language("\uabc0", "en") == "mni"
    assert detect_language("okay", "gu") == "gu"
    assert detect_language("haan", "kn") == "kn"


def test_noisy_clip_is_read_back_until_a_clear_yes():
    from datetime import date

    from app import turns
    from app.gemini import Heard, HeardItem

    token = turns.open_session("t-nagar", "karthik")["token"]
    clips = [
        Heard(
            transcript="horn traffic 10 kg akki 2 dina horn",
            kind="unclear",
            language="kn",
            days=2,
            items=[HeardItem(product_text="rice", qty=10, unit="kg")],
        ),
        Heard(transcript="horn horn horn", kind="unclear", language="en"),
        Heard(transcript="ok maybe", kind="unclear", language="kn"),
        Heard(transcript="houdu", kind="yes", language="kn"),
        Heard(transcript="horn again", kind="unclear", language="kn"),
    ]

    def fake_hear(audio, mime, card):
        del audio, mime, card
        return clips.pop(0)

    original = turns.hear
    turns.hear = fake_hear
    day = date(2026, 12, 5)
    try:
        heard = turns.take_audio_turn(token, b"x" * 1000, "audio/webm", "noise-1", day)
        assert heard["language"] == "kn"
        assert heard["phase"] == "awaiting_summary_yes"
        assert "ಸರಿಯಾ?" in heard["reply_text"]
        assert heard["order_code"] is None

        buried = turns.take_audio_turn(token, b"x" * 1000, "audio/webm", "noise-2", day)
        assert buried["phase"] == "awaiting_summary_yes"
        assert buried["language"] == "kn"
        assert "ಮತ್ತೆ ಹೇಳುತ್ತೇನೆ" in buried["reply_text"]

        muffled = turns.take_audio_turn(token, b"x" * 1000, "audio/webm", "noise-3", day)
        assert muffled["phase"] == "awaiting_summary_yes"
        assert muffled["order_code"] is None
        assert "ಮತ್ತೆ ಹೇಳುತ್ತೇನೆ" in muffled["reply_text"]

        agreed = turns.take_audio_turn(token, b"x" * 1000, "audio/webm", "noise-4", day)
        assert agreed["language"] == "kn"
        assert agreed["phase"] == "quoted"
        assert agreed["order_code"] is None
        assert "928.20" in agreed["reply_text"]

        still = turns.take_audio_turn(token, b"x" * 1000, "audio/webm", "noise-5", day)
        assert still["phase"] == "quoted"
        assert still["language"] == "kn"
        assert still["order_code"] is None
        assert "ಮತ್ತೆ ಹೇಳುತ್ತೇನೆ" in still["reply_text"]
    finally:
        turns.hear = original


if __name__ == "__main__":
    test_last_quantity_and_language_survive_and_bad_days_do_not()
    test_unclear_kind_when_the_model_invents_one()
    test_every_language_code_is_kept()
    test_noisy_clip_is_read_back_until_a_clear_yes()
    print("voice parse ok")


def test_a_garbled_transcript_is_asked_again_and_keeps_the_language():
    from datetime import date

    from app import turns
    from app.gemini import Heard

    token = turns.open_session("kilpauk", "divya")["token"]
    turns.SESSIONS[token]["language"] = "kn"
    original = turns.hear
    turns.hear = lambda audio, mime, card: Heard(transcript="원두 디나", kind="slots", language="kn", days=1)
    try:
        reply = turns.take_audio_turn(token, b"x" * 1000, "audio/webm", "garble-1", date(2026, 12, 5))
    finally:
        turns.hear = original
    assert reply["language"] == "kn"
    assert reply["phase"] == "collecting"
    assert reply["transcript"] == ""
