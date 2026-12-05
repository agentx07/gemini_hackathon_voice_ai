"""Proves the two yeses, the credit block, and the same-order update."""

from datetime import date

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
DAY = "2026-12-05"


def say(token: str, text: str, turn: str) -> dict:
    response = client.post(
        "/v1/turns",
        json={"token": token, "text": text, "client_turn_id": turn, "confirm_on": DAY},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_anna_nagar_is_blocked_before_a_price_yes():
    token = client.post("/v1/sessions", json={"shop_code": "anna-nagar"}).json()["token"]
    summary = say(token, "Mujhe 10 kg rice kal tak chahiye", "a1")
    assert summary["phase"] == "awaiting_summary_yes"
    assert summary["language"] == "hi"
    assert "Sahi hai?" in summary["reply_text"]
    assert "945" not in summary["reply_text"]
    blocked = say(token, "haan", "a2")
    assert blocked["phase"] == "collecting"
    assert blocked["language"] == "hi"
    assert "19500" in blocked["reply_text"]
    assert "20000" in blocked["reply_text"]
    assert "928" not in blocked["reply_text"]


def test_t_nagar_cod_then_update_same_order():
    token = client.post("/v1/sessions", json={"shop_code": "t-nagar"}).json()["token"]
    summary = say(token, "I want 10 kg rice within 2 days", "t1")
    assert summary["phase"] == "awaiting_summary_yes"
    assert "10 kg rice" in summary["reply_text"]
    quote = say(token, "confirm", "t2")
    assert quote["phase"] == "quoted"
    assert "928.20" in quote["reply_text"]
    assert "COD" in quote["reply_text"]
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
    assert "version 2" in updated["reply_text"]


def test_same_breath_correction_does_not_check_early():
    token = client.post("/v1/sessions", json={"shop_code": "t-nagar"}).json()["token"]
    heard = say(token, "10 kg nahi 20 kg rice kal tak", "c1")
    assert heard["phase"] == "awaiting_summary_yes"
    assert "20 kg" in heard["reply_text"]
    assert "928.20" not in heard["reply_text"]


def test_unclear_yes_stays_on_the_quote():
    token = client.post("/v1/sessions", json={"shop_code": "t-nagar"}).json()["token"]
    say(token, "I want 10 kg rice within 2 days", "u1")
    quote = say(token, "confirm", "u2")
    assert quote["phase"] == "quoted"
    stuck = say(token, "maybe", "u3")
    assert stuck["phase"] == "quoted"
    assert stuck["order_code"] is None
    assert "928.20" not in stuck["reply_text"]
    placed = say(token, "confirm", "u4")
    assert placed["phase"] == "placed"
    assert placed["order_code"] is not None


def test_tamil_summary_uses_tamil():
    token = client.post("/v1/sessions", json={"shop_code": "t-nagar"}).json()["token"]
    summary = say(token, "10 kg அரிசி நாளைக்கு", "ta1")
    assert summary["phase"] == "awaiting_summary_yes"
    assert summary["language"] == "ta"
    assert "Sariya?" in summary["reply_text"]
    assert "928.20" not in summary["reply_text"]


def test_erp_shows_accounts_orders_and_journal():
    body = client.get("/v1/erp").json()
    assert any(row["account_code"] == "AR" and row["balance"] > 0 for row in body["accounts"])
    order = next(row for row in body["orders"] if row["order_code"] == "ORD-1025")
    assert order["version"] == 2
    assert order["term_code"] == "COD"
    history = [event for event in body["events"] if event["order_code"] == "ORD-1025"]
    assert [event["event_type"] for event in history] == ["created", "amended"]
    assert any(line["order_code"] == "ORD-1025" and line["memo"] == "Amendment" for line in body["journal"])


if __name__ == "__main__":
    test_anna_nagar_is_blocked_before_a_price_yes()
    test_t_nagar_cod_then_update_same_order()
    test_same_breath_correction_does_not_check_early()
    test_unclear_yes_stays_on_the_quote()
    test_tamil_summary_uses_tamil()
    test_erp_shows_accounts_orders_and_journal()
    print("flow ok", date.today().isoformat())
