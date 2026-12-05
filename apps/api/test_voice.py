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


if __name__ == "__main__":
    test_last_quantity_and_language_survive_and_bad_days_do_not()
    test_unclear_kind_when_the_model_invents_one()
    print("voice parse ok")
