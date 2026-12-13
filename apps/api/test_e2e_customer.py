"""New shop signs up, logs in, and places an order by typing. An old shop still can.
The fixed code 253095 is recorded here as a hole: it verifies every pending shop.
"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app import auth, books_mock, mailer, signup
from app.india import checksum_char
from app.main import app

client = TestClient(app)
DAY = "2026-12-13"
ACCOUNTS_PATH = Path(__file__).parent / "local_accounts.json"
SENT: list[dict] = []
CREATED: list[tuple[str, str]] = []


def _capture(details: dict, code: str) -> None:
    SENT.append({"code": code, "email": details["email"]})


def _gstin(serial: str) -> str:
    body = f"33{serial}1Z"
    return body + checksum_char(body)


def _form(username: str, gstin: str, shop_name: str) -> dict:
    return {
        "display_name": "Trial Owner",
        "username": username,
        "password": "trial-pass-1",
        "email": f"{username}@shop.example",
        "shop_name": shop_name,
        "gstin": gstin,
        "street": "12 Market Road",
        "state": "Tamil Nadu",
        "area": "Adyar",
    }


def _start(form: dict) -> dict:
    response = client.post("/v1/signup", json=form)
    assert response.status_code == 200, response.text
    CREATED.append((form["username"], ""))
    return response.json()


def _verify(pending_id: str, code: str = "253095") -> dict:
    response = client.post("/v1/signup/verify", json={"pending_id": pending_id, "code": code})
    assert response.status_code == 200, response.text
    return response.json()


def _login(username: str, password: str, screen: str = "shop") -> dict:
    response = client.post(
        "/v1/login",
        json={"username": username, "password": password, "screen": screen},
    )
    return response


def _say(token: str, text: str, turn: str) -> dict:
    response = client.post(
        "/v1/turns",
        json={"token": token, "text": text, "client_turn_id": turn, "confirm_on": DAY},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_new_shop_from_signup_through_a_typed_order():
    form = _form("freshshop", _gstin("BBBBB1111B"), "Fresh Trial Stores")
    blocked = client.post("/v1/login", json={"username": "freshshop", "password": form["password"], "screen": "shop"})
    assert blocked.status_code == 401

    started = _start(form)
    wrong = client.post("/v1/signup/verify", json={"pending_id": started["pending_id"], "code": "000000"})
    assert wrong.status_code == 400
    assert auth.account_for("freshshop") is None

    verified = _verify(started["pending_id"])
    assert verified["username"] == "freshshop"
    signed = _login("freshshop", form["password"])
    assert signed.status_code == 200, signed.text
    body = signed.json()
    assert body["shop_name"] == "Fresh Trial Stores"
    token = body["token"]
    CREATED[0] = ("freshshop", body["shop_code"])

    summary = _say(token, "I want 2 kg rice within 1 day", "n1")
    assert summary["phase"] == "awaiting_summary_yes", summary["reply_text"]
    assert "2 kg rice" in summary["reply_text"]
    quote = _say(token, "yes", "n2")
    assert quote["phase"] == "quoted", quote["reply_text"]
    placed = _say(token, "yes", "n3")
    assert placed["phase"] == "placed", placed["reply_text"]
    assert placed["order_code"]
    history = client.get("/v1/shop/orders", params={"token": token})
    assert history.status_code == 200
    assert any(row["order_code"] == placed["order_code"] for row in history.json()["orders"])
    books = client.get("/v1/erp", params={"token": token})
    assert books.status_code == 401
    client.post("/v1/logout", json={"token": token})


def test_old_shop_still_logs_in_and_places_an_order():
    accounts = {
        row["username"]: row["password"]
        for row in json.loads(ACCOUNTS_PATH.read_text(encoding="utf-8"))
        if row.get("password")
    }
    signed = _login("karthik", accounts["karthik"])
    assert signed.status_code == 200, signed.text
    assert signed.json()["shop_code"] == "t-nagar"
    token = signed.json()["token"]
    summary = _say(token, "I want 1 kg dal within 2 days", "o1")
    assert summary["phase"] == "awaiting_summary_yes", summary["reply_text"]
    quote = _say(token, "yes", "o2")
    assert quote["phase"] == "quoted", quote["reply_text"]
    placed = _say(token, "yes", "o3")
    assert placed["phase"] == "placed", placed["reply_text"]
    assert placed["card"]["payment"]["term_code"] == "COD"
    client.post("/v1/logout", json={"token": token})


def test_one_code_verifies_every_pending_signup():
    """Hole: 253095 is not a secret. It opens a shop the caller did not start, if they hold the pending id."""
    first = _start(_form("holeone", _gstin("CCCCC2222C"), "Hole One Stores"))
    second = _start(_form("holetwo", _gstin("DDDDD3333D"), "Hole Two Stores"))
    assert SENT[-1]["code"] == "253095"
    assert SENT[-2]["code"] == "253095"
    _verify(second["pending_id"], SENT[0]["code"])
    signed = _login("holetwo", "trial-pass-1")
    assert signed.status_code == 200, signed.text
    client.post("/v1/logout", json={"token": signed.json()["token"]})
    _verify(first["pending_id"])
    client.post("/v1/logout", json={"token": _login("holeone", "trial-pass-1").json()["token"]})


def test_copying_the_state_example_blocks_the_next_shop():
    """The GSTIN shown for a state is a real number. The second shop that uses it is refused."""
    states = client.get("/v1/states").json()
    example = states["gstin_examples"]["Tamil Nadu"]
    started = _start(_form("examplecopy", example, "Example Copy Stores"))
    _verify(started["pending_id"])
    again = client.post("/v1/signup", json=_form("examplecopy2", example, "Example Copy Two"))
    assert again.status_code == 409
    assert "GSTIN" in again.json()["detail"]


def _cleanup(snapshot: str | None):
    for username, _code in CREATED:
        auth.ACCOUNTS.pop(username, None)
    for code in (
        "fresh-trial-stores",
        "hole-one-stores",
        "hole-two-stores",
        "example-copy-stores",
    ):
        books_mock.SHOPS.pop(code, None)
    signup._PENDING.clear()
    if snapshot is None:
        ACCOUNTS_PATH.unlink(missing_ok=True)
    else:
        ACCOUNTS_PATH.write_text(snapshot, encoding="utf-8")


if __name__ == "__main__":
    mailer.send_signup = _capture
    snapshot = ACCOUNTS_PATH.read_text(encoding="utf-8") if ACCOUNTS_PATH.is_file() else None
    try:
        test_new_shop_from_signup_through_a_typed_order()
        test_old_shop_still_logs_in_and_places_an_order()
        test_one_code_verifies_every_pending_signup()
        test_copying_the_state_example_blocks_the_next_shop()
        print("e2e ok")
    finally:
        _cleanup(snapshot)
