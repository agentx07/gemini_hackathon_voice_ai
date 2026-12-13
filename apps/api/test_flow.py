"""Proves the two yeses, the credit block, and the same-order update."""

import json
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
DAY = "2026-12-05"

_ACCOUNTS = {
    row["username"]: row["password"]
    for row in json.loads((Path(__file__).parent / "local_accounts.json").read_text(encoding="utf-8"))
    if row.get("password")
}
HELD: dict[str, str] = {}
SHOP_USER = {
    "anna-nagar": "meena",
    "t-nagar": "karthik",
    "kilpauk": "divya",
}


def shop_token(shop_code: str) -> str:
    username = SHOP_USER[shop_code]
    password = _ACCOUNTS[username]
    previous = HELD.get(username)
    if previous:
        client.post("/v1/logout", json={"token": previous})
    response = client.post(
        "/v1/login",
        json={"username": username, "password": password, "screen": "shop"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["shop_code"] == shop_code
    HELD[username] = body["token"]
    return body["token"]


def manager_token() -> str:
    previous = HELD.get("arun")
    if previous:
        client.post("/v1/logout", json={"token": previous})
    response = client.post(
        "/v1/login",
        json={"username": "arun", "password": _ACCOUNTS["arun"], "screen": "books"},
    )
    assert response.status_code == 200, response.text
    token = response.json()["token"]
    HELD["arun"] = token
    return token


def say(token: str, text: str, turn: str) -> dict:
    response = client.post(
        "/v1/turns",
        json={"token": token, "text": text, "client_turn_id": turn, "confirm_on": DAY},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_anna_nagar_is_blocked_before_a_price_yes():
    token = shop_token("anna-nagar")
    summary = say(token, "Mujhe 10 kg rice kal tak chahiye", "a1")
    assert summary["phase"] == "awaiting_summary_yes"
    assert summary["language"] == "hi"
    assert "सही है?" in summary["reply_text"]
    assert "945" not in summary["reply_text"]
    blocked = say(token, "haan", "a2")
    assert blocked["phase"] == "collecting"
    assert blocked["language"] == "hi"
    assert "19500" in blocked["reply_text"]
    assert "20000" in blocked["reply_text"]
    assert "928" not in blocked["reply_text"]


def test_t_nagar_cod_then_update_same_order():
    token = shop_token("t-nagar")
    summary = say(token, "I want 10 kg rice within 2 days", "t1")
    assert summary["phase"] == "awaiting_summary_yes"
    assert "10 kg rice" in summary["reply_text"]
    assert "7 Dec" in summary["reply_text"]
    assert summary["card"]["arrives"] == "2026-12-07"
    assert "2026-12-19" not in summary["reply_text"]
    quote = say(token, "confirm", "t2")
    assert quote["phase"] == "quoted"
    assert "928.20" in quote["reply_text"]
    assert "7 Dec" in quote["reply_text"]
    assert "19 Dec" not in quote["reply_text"]
    assert "COD" not in quote["reply_text"]
    assert quote["card"]["payment"]["term_code"] == "COD"
    placed = say(token, "confirm", "t3")
    assert placed["phase"] == "placed"
    assert placed["order_code"] == "ORD-1025"
    assert "thank you" in placed["reply_text"].lower()
    assert placed["card"]["kind"] == "placed"
    assert placed["card"]["money"]["total"] == 928.2
    assert placed["card"]["payment"]["term_code"] == "COD"
    again = say(token, "confirm", "t3")
    assert again["order_code"] == "ORD-1025"
    change = say(token, "20 kg kar do", "t4")
    assert change["phase"] == "awaiting_amend_yes"
    assert "ORD-1025" in change["reply_text"]
    requote = say(token, "haan", "t5")
    assert requote["phase"] == "quoted_amendment"
    updated = say(token, "confirm", "t6")
    assert updated["order_code"] == "ORD-1025"
    assert updated["card"]["version"] == 2


def test_same_breath_correction_does_not_check_early():
    token = shop_token("t-nagar")
    heard = say(token, "10 kg nahi 20 kg rice kal tak", "c1")
    assert heard["phase"] == "awaiting_summary_yes"
    assert "20" in heard["reply_text"]
    assert "चावल" in heard["reply_text"]
    assert "928.20" not in heard["reply_text"]


def test_unclear_yes_stays_on_the_quote():
    token = shop_token("t-nagar")
    say(token, "I want 10 kg rice within 2 days", "u1")
    quote = say(token, "confirm", "u2")
    assert quote["phase"] == "quoted"
    stuck = say(token, "maybe", "u3")
    assert stuck["phase"] == "quoted"
    assert stuck["order_code"] is None
    assert "Let me say that again" in stuck["reply_text"]
    assert "928.20" in stuck["reply_text"]
    assert "7 Dec" in stuck["reply_text"]
    assert "19 Dec" not in stuck["reply_text"]
    placed = say(token, "confirm", "u4")
    assert placed["phase"] == "placed"
    assert placed["order_code"] is not None


def test_tamil_summary_uses_tamil():
    token = shop_token("t-nagar")
    summary = say(token, "10 kg அரிசி நாளைக்கு", "ta1")
    assert summary["phase"] == "awaiting_summary_yes"
    assert summary["language"] == "ta"
    assert "சரியா?" in summary["reply_text"]
    assert "928.20" not in summary["reply_text"]


def test_several_items_and_a_note_stay_on_one_order():
    token = shop_token("kilpauk")
    summary = say(token, "10 kg rice, 5 kg dal and 2 litre oil within 2 days. Please pack the rice tight", "m1")
    assert summary["phase"] == "awaiting_summary_yes"
    assert "10 kg rice" in summary["reply_text"]
    assert "5 kg dal" in summary["reply_text"]
    assert "2 l oil" in summary["reply_text"]
    assert "1699" not in summary["reply_text"]
    assert summary["card"]["note"] == "pack the rice tight"
    assert "7 Dec" in summary["reply_text"]
    assert summary["card"]["arrives"] == "2026-12-07"
    quote = say(token, "confirm", "m2")
    assert quote["phase"] == "quoted"
    assert "7 Dec" in quote["reply_text"]
    assert "2026-12-19" not in quote["reply_text"]
    assert "NET14" not in quote["reply_text"]
    assert len(quote["card"]["lines"]) == 3
    placed = say(token, "confirm", "m3")
    assert placed["phase"] == "placed"
    assert "thank you" in placed["reply_text"].lower()
    assert placed["card"]["money"]["goods_ex_gst"] == 1550
    quiet = say(token, "haan", "m4")
    assert quiet["phase"] == "placed"
    assert quiet["reply_text"] == ""
    assert quiet["order_code"] == placed["order_code"]


def test_yes_and_repeat_stay_in_the_speakers_language():
    hindi = shop_token("t-nagar")
    summary = say(hindi, "Mujhe 10 kg chawal 2 din mein chahiye", "h1")
    assert summary["language"] == "hi"
    assert "सही है?" in summary["reply_text"]
    assert "दिसंबर" in summary["reply_text"]
    assert "us din" not in summary["reply_text"].lower()
    quote = say(hindi, "okay", "h2")
    assert quote["language"] == "hi"
    assert quote["phase"] == "quoted"
    assert "आएगा" in quote["reply_text"]
    assert "2026-12-19" not in quote["reply_text"]
    again = say(hindi, "phir se bolo", "h3")
    assert again["language"] == "hi"
    assert again["phase"] == "quoted"
    assert "फिर से सुनिए" in again["reply_text"]
    assert "दिसंबर" in again["reply_text"]
    added = say(hindi, "5 kg dal us din ko", "h4")
    assert added["language"] == "hi"
    assert added["card"]["arrives"] == "2026-12-07"
    assert "US" not in added["reply_text"]
    assert {item["product"] for item in added["card"]["lines"]} == {"rice", "dal"}

    tamil = shop_token("t-nagar")
    heard = say(tamil, "10 kg அரிசி 2 naal la", "s1")
    assert heard["language"] == "ta"
    assert "சரியா?" in heard["reply_text"]
    assert "டிசம்பர்" in heard["reply_text"]
    agreed = say(tamil, "saari", "s2")
    assert agreed["language"] == "ta"
    assert agreed["phase"] == "quoted"
    assert "வரும்" in agreed["reply_text"]
    assert "19 Dec" not in agreed["reply_text"]
    repeated = say(tamil, "thirumba sollu", "s3")
    assert repeated["language"] == "ta"
    assert repeated["phase"] == "quoted"
    assert "திரும்பச் சொல்கிறேன்" in repeated["reply_text"]


def test_shopkeeper_can_speak_any_language():
    samples = [
        ("mane 10 kg chokha 2 divas ma joie", "gu", "બરાબર છે?"),
        ("nanage 10 kg akki 2 dina beku", "kn", "ಸರಿಯಾ?"),
        ("naku 10 kg biyyam 2 roju kavali", "te", "సరేనా?"),
        ("10 kg അരി 2 ദിവസം", "ml", "ശരിയാണോ?"),
        ("10 kg तांदूळ 2 दिवस", "mr", "बरोबर आहे?"),
        ("10 kg চাল 2 দিন", "bn", "ঠিক আছে?"),
        ("10 kg চাউল 2 দিন", "as", "ঠিক আছেনে?"),
        ("10 kg ਚੌਲ 2 ਦਿਨ", "pa", "ਠੀਕ ਹੈ?"),
        ("10 kg ଚାଉଳ 2 ଦିନ", "or", "ଠିକ୍ ଅଛି?"),
        ("10 kg چاول 2 دن", "ur", "ٹھیک ہے؟"),
        ("10 kg चामल 2 दिन", "ne", "ठिक हो?"),
        ("10 kg ચોખા 2 દિવસ", "gu", "બરાબર છે?"),
        ("10 kg ಅಕ್ಕಿ 2 ದಿನ", "kn", "ಸರಿಯಾ?"),
        ("10 kg బియ్యం 2 రోజులు", "te", "సరేనా?"),
    ]
    for text, language, marker in samples:
        token = shop_token("t-nagar")
        summary = say(token, text, f"lang-{language}-{marker[:2]}")
        assert summary["language"] == language, (text, summary["language"], summary["reply_text"])
        assert summary["phase"] == "awaiting_summary_yes", (text, summary["phase"], summary["reply_text"])
        assert marker in summary["reply_text"], (text, summary["reply_text"])
        assert "928.20" not in summary["reply_text"]
    token = shop_token("t-nagar")
    summary = say(token, "mane 10 kg chokha 2 divas ma joie", "gu-stay-1")
    agreed = say(token, "okay", "gu-stay-2")
    assert agreed["language"] == "gu"
    assert agreed["phase"] == "quoted"
    assert "રૂપિયા" in agreed["reply_text"]
    assert summary["language"] == "gu"


def test_new_order_starts_again_for_the_same_shop():
    token = shop_token("t-nagar")
    say(token, "I want 10 kg rice within 2 days", "n1")
    say(token, "confirm", "n2")
    placed = say(token, "confirm", "n3")
    assert placed["phase"] == "placed"
    fresh = client.post("/v1/sessions/new-order", json={"token": token})
    assert fresh.status_code == 200
    assert fresh.json()["phase"] == "collecting"
    assert fresh.json()["shop_code"] == "t-nagar"
    assert fresh.json()["order_code"] is None


def test_books_need_the_manager_sign_in():
    shop = shop_token("t-nagar")
    assert client.get("/v1/erp").status_code == 401
    assert client.get("/v1/erp", params={"token": shop}).status_code == 401
    assert client.post("/v1/login", json={"username": "arun", "password": "nope", "screen": "books"}).status_code == 401
    assert client.post(
        "/v1/login",
        json={"username": "meena", "password": _ACCOUNTS["meena"], "screen": "books"},
    ).status_code == 403
    opened = manager_token()
    body = client.get("/v1/erp", params={"token": opened}).json()
    assert body["warehouse_name"] == "Mandi House"
    assert any(row["account_code"] == "AR" and row["balance"] > 0 for row in body["accounts"])


def test_one_person_one_session_and_the_shop_can_see_past_orders():
    token = shop_token("t-nagar")
    listed = client.get("/v1/shop/orders", params={"token": token})
    assert listed.status_code == 200
    assert any(row["order_code"] == "ORD-1025" for row in listed.json()["orders"])
    again = client.post(
        "/v1/login",
        json={"username": "karthik", "password": _ACCOUNTS["karthik"], "screen": "shop"},
    )
    assert again.status_code == 409
    other = client.post(
        "/v1/login",
        json={"username": "leela", "password": _ACCOUNTS["leela"], "screen": "shop"},
    )
    assert other.status_code == 200
    assert other.json()["shop_code"] == "anna-nagar"
    assert client.get("/v1/sessions/current", params={"token": token}).status_code == 200
    client.post("/v1/logout", json={"token": other.json()["token"]})


def test_erp_shows_accounts_orders_and_journal():
    token = manager_token()
    body = client.get("/v1/erp", params={"token": token}).json()
    assert any(row["account_code"] == "AR" and row["balance"] > 0 for row in body["accounts"])
    order = next(row for row in body["orders"] if row["order_code"] == "ORD-1025")
    assert order["version"] == 2
    assert order["term_code"] == "COD"
    history = [event for event in body["events"] if event["order_code"] == "ORD-1025"]
    assert [event["event_type"] for event in history] == ["created", "amended"]
    assert any(line["order_code"] == "ORD-1025" and line["memo"] == "Amendment" for line in body["journal"])


def test_chat_belongs_to_the_shop_and_expires_without_the_order():
    from datetime import datetime, timedelta, timezone

    from app import chat

    token = shop_token("t-nagar")
    listed = client.get("/v1/shop/orders", params={"token": token})
    assert listed.status_code == 200
    order = next(row for row in listed.json()["orders"] if row["order_code"] == "ORD-1025")
    assert any(line["role"] == "shop" and "I want 10 kg rice within 2 days" in line["body"] for line in order["chat"])
    assert sum(1 for line in order["chat"] if "ORD-1025 is placed" in line["body"]) == 1
    other = shop_token("kilpauk")
    foreign = client.get("/v1/shop/orders", params={"token": other}).json()
    leaked = [line["body"] for row in foreign["orders"] for line in row.get("chat") or []]
    assert not any("I want 10 kg rice within 2 days" in text for text in leaked)
    assert client.get("/v1/erp/chat", params={"order_code": "ORD-1025"}).status_code == 401
    assert client.get("/v1/erp/chat", params={"token": other, "order_code": "ORD-1025"}).status_code == 401
    desk = manager_token()
    seen = client.get("/v1/erp/chat", params={"token": desk, "order_code": "ORD-1025"})
    assert seen.status_code == 200
    assert any("I want 10 kg rice within 2 days" in line["body"] for line in seen.json()["messages"])
    chat.stamp_order("ORD-1025", datetime.now(timezone.utc) - timedelta(days=31))
    kept = client.get("/v1/shop/orders", params={"token": shop_token("t-nagar")}).json()
    row = next(item for item in kept["orders"] if item["order_code"] == "ORD-1025")
    assert row["chat"] == []
    gone = client.get("/v1/erp/chat", params={"token": manager_token(), "order_code": "ORD-1025"}).json()
    assert gone["messages"] == []


if __name__ == "__main__":
    test_anna_nagar_is_blocked_before_a_price_yes()
    test_t_nagar_cod_then_update_same_order()
    test_same_breath_correction_does_not_check_early()
    test_unclear_yes_stays_on_the_quote()
    test_tamil_summary_uses_tamil()
    test_several_items_and_a_note_stay_on_one_order()
    test_yes_and_repeat_stay_in_the_speakers_language()
    test_shopkeeper_can_speak_any_language()
    test_new_order_starts_again_for_the_same_shop()
    test_books_need_the_manager_sign_in()
    test_one_person_one_session_and_the_shop_can_see_past_orders()
    test_erp_shows_accounts_orders_and_journal()
    test_chat_belongs_to_the_shop_and_expires_without_the_order()
    print("flow ok", date.today().isoformat())
