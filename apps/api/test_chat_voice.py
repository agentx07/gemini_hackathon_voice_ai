"""Chat store, English brackets, fast product lookup, and the streaming voice. No database needed."""

import os
import time

import pytest
from fastapi.testclient import TestClient

from app import chat, turns, voice
from app.gemini import parse_heard
from app.main import app
from app.understand import PRODUCT_INDEX, canonical_product
from test_flow import manager_token, shop_token

client = TestClient(app)


def _wait_for(check, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def test_product_lookup_is_a_hash_hit_in_every_language():
    words = {"चावल": "rice", "ચોખા": "rice", "तांदूळ": "rice", "ಅಕ್ಕಿ": "rice", "பருப்பு": "dal", "ਤੇਲ": "oil", "साबण": "soap", "Rice": "rice"}
    for word, expected in words.items():
        assert canonical_product(word) == expected
    assert canonical_product("दस किलो चावल") == "rice"  # a token inside a phrase
    assert canonical_product("nothing here") is None
    assert len(PRODUCT_INDEX) > 60


def test_lookup_is_fast_for_many_calls():
    started = time.perf_counter()
    for _ in range(20000):
        canonical_product("ચોખા")
    assert time.perf_counter() - started < 0.5


def test_heard_keeps_native_text_and_english_and_survives_a_list():
    heard = parse_heard([{"transcript": "mujhe 10 kilo chawal chahiye", "english": "I need 10 kilo rice", "kind": "slots", "language": "hi"}])
    assert heard.english == "I need 10 kilo rice"
    assert heard.language == "hi"


@pytest.fixture
def memory_only(monkeypatch):
    """Keep these tests in memory so they do not depend on a database."""
    monkeypatch.setattr(chat.settings, "books_mode", "mock")
    monkeypatch.setattr(chat, "translate", lambda text: "")


def test_chat_keeps_the_english_line_beside_the_native_one(memory_only):
    thread = chat.open_thread("anna-nagar")
    chat.append(thread, "shop", "दस किलो चावल", "hi", "collecting", body_en="ten kilo rice")
    chat.append(thread, "warehouse", "कितने दिन में?", "hi", "collecting", body_en="In how many days?")
    lines = chat.for_thread(thread, "anna-nagar")
    assert [m["role"] for m in lines] == ["shop", "warehouse"]
    assert lines[0]["body"] == "दस किलो चावल"
    assert lines[0]["body_en"] == "ten kilo rice"
    assert chat.for_thread(thread, "t-nagar") == []  # another shop cannot read it


def test_a_text_turn_is_saved_and_the_manager_can_read_it_after_the_order(memory_only):
    token = shop_token("anna-nagar")
    turn = client.post("/v1/turns", json={"token": token, "text": "I want 10 kg rice", "client_turn_id": "c-1"}).json()
    assert turn["reply_text"]
    mine = client.get("/v1/shop/orders", params={"token": token}).json()["open_chat"]
    assert [m["role"] for m in mine] == ["shop", "warehouse"]
    assert mine[0]["body"] == "I want 10 kg rice"
    assert client.get("/v1/erp/chat", params={"order_code": "x"}).status_code == 401
    assert client.get("/v1/erp/chat", params={"token": manager_token(), "order_code": "x"}).status_code == 200


@pytest.mark.skipif(chat.settings.books_mode != "db", reason="needs BOOKS_MODE=db and Postgres")
def test_chat_english_is_written_to_postgres(monkeypatch):
    monkeypatch.setattr(chat, "translate", lambda text: "ten kilo rice (translated)")
    thread = chat.open_thread("kilpauk")
    chat.append(thread, "shop", "દસ કિલો ચોખા", "gu", "collecting")
    assert _wait_for(lambda: all(r["body_en"] for r in chat.for_thread(thread, "kilpauk")))
    rows = chat.for_thread(thread, "kilpauk")
    assert rows[0]["body"] == "દસ કિલો ચોખા"
    assert rows[0]["body_en"] == "ten kilo rice (translated)"


def test_speak_stream_needs_a_session():
    assert client.post("/v1/speak/stream", json={"token": "nope", "text": "hi", "language": "en"}).status_code == 401


needs_gemini = pytest.mark.skipif(not voice.gemini_voice_ready(), reason="no Gemini key")


@needs_gemini
@pytest.mark.parametrize("language,text", [("en", "Ten kilo rice, tomorrow. Is that right?"), ("hi", "दस किलो चावल, कल तक। क्या यह सही है?"), ("gu", "દસ કિલો ચોખા, આવતીકાલે. સાચું છે?")])
def test_gemini_voice_streams_audio_in_every_language(language, text):
    voice._PCM_CACHE.clear()
    session = {"token": shop_token("anna-nagar")}
    started = time.perf_counter()
    with client.stream("POST", "/v1/speak/stream", json={"token": session["token"], "text": text, "language": language}) as response:
        if response.status_code in (502, 503):
            pytest.skip("Gemini voice daily quota used up; the app fell back to the Microsoft voice")
        assert response.status_code == 200
        assert response.headers["x-sample-rate"] == "24000"
        size = 0
        first = None
        for part in response.iter_bytes():
            if first is None:
                first = time.perf_counter() - started
            size += len(part)
    assert size > 20000  # at least about 0.4 s of 24 kHz speech
    assert first is not None and first < 6
    # the same line a second time comes from the cache
    again = time.perf_counter()
    with client.stream("POST", "/v1/speak/stream", json={"token": session["token"], "text": text, "language": language}) as response:
        assert sum(len(p) for p in response.iter_bytes()) == size
    assert time.perf_counter() - again < 1.0
