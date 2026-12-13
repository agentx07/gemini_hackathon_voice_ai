"""A shop is written only after the 6-digit code. The mail names their address and goes to the notify inbox."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app import auth, books_mock, mailer, signup
from app.config import settings
from app.india import checksum_char, state_names, valid_gstin
from app.main import app

client = TestClient(app)
ACCOUNTS_PATH = Path(__file__).parent / "local_accounts.json"
SENT: list[dict] = []


def _gstin(state_code: str, pan: str = "AAAAA0000A") -> str:
    body = f"{state_code}{pan}1Z"
    return body + checksum_char(body)


def _capture(details: dict, code: str) -> None:
    SENT.append(
        {
            "details": details,
            "code": code,
            "to": mailer.build_message(details, code)["To"],
            "body": mailer.message_body(details, code),
        }
    )


def _form(username: str, gstin: str, shop_name: str) -> dict:
    return {
        "display_name": "Ravi Kumar",
        "username": username,
        "password": "signup-test-pass",
        "email": "ravi@shop.example",
        "shop_name": shop_name,
        "gstin": gstin,
        "street": "12 Market Road",
        "state": "Tamil Nadu",
        "area": "Anna Nagar",
    }


def test_states_cover_india():
    body = client.get("/v1/states").json()
    assert body["country"] == "India"
    assert len(body["states"]) == len(state_names()) == 36
    assert "Tamil Nadu" in body["states"]
    assert "Ladakh" in body["states"]
    assert "Chennai" not in body["states"]


def test_gstin_matches_the_state():
    tamil = _gstin("33")
    assert valid_gstin(tamil, "Tamil Nadu")
    assert valid_gstin("27AAPFU0939F1ZV", "Maharashtra")
    assert not valid_gstin(tamil, "Kerala")
    assert not valid_gstin("33AAAAA0000A1Z1", "Tamil Nadu")


def test_code_writes_the_shop_and_the_mail_stays_in_one_inbox():
    assert settings.books_mode == "mock"
    username = "signupdemo"
    gstin = _gstin("33")
    form = _form(username, gstin, "Signup Demo Stores")
    before = auth.account_for(username)
    assert before is None

    duplicate = client.post(
        "/v1/signup",
        json=_form("meena", gstin, "Another Stores"),
    )
    assert duplicate.status_code == 409
    assert SENT == []

    started = client.post("/v1/signup", json=form)
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["email"] == "ravi@shop.example"
    assert SENT[0]["code"] == "253095"
    assert auth.account_for(username) is None
    assert SENT[0]["to"] == mailer.notify_address()
    assert SENT[0]["to"] != body["email"]
    assert "ravi@shop.example" in SENT[0]["body"]
    assert SENT[0]["code"] in SENT[0]["body"]
    assert form["password"] not in SENT[0]["body"]
    assert "password_hash" not in SENT[0]["details"]

    wrong = client.post("/v1/signup/verify", json={"pending_id": body["pending_id"], "code": "000000"})
    if SENT[0]["code"] != "000000":
        assert wrong.status_code == 400
        assert auth.account_for(username) is None

    verified = client.post(
        "/v1/signup/verify",
        json={"pending_id": body["pending_id"], "code": SENT[0]["code"]},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["username"] == username

    signed = client.post(
        "/v1/login",
        json={"username": username, "password": form["password"], "screen": "shop"},
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["shop_name"] == "Signup Demo Stores"
    client.post("/v1/logout", json={"token": signed.json()["token"]})

    late_name = "signupexpire"
    late = client.post("/v1/signup", json=_form(late_name, _gstin("33", "BBBBB0000B"), "Late Stores"))
    assert late.status_code == 200, late.text
    pending_id = late.json()["pending_id"]
    signup._PENDING[pending_id]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=5)
    expired = client.post("/v1/signup/verify", json={"pending_id": pending_id, "code": SENT[-1]["code"]})
    assert expired.status_code == 410
    assert auth.account_for(late_name) is None


def _cleanup(snapshot: str | None):
    for username in ("signupdemo", "signupexpire"):
        auth.ACCOUNTS.pop(username, None)
    for code in ("signup-demo-stores", "late-stores"):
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
        test_states_cover_india()
        test_gstin_matches_the_state()
        test_code_writes_the_shop_and_the_mail_stays_in_one_inbox()
        print("signup ok")
    finally:
        _cleanup(snapshot)
