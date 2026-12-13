"""Chat store, English brackets, fast product lookup, and the streaming voice. No database needed."""

import os
import time

import pytest
from fastapi.testclient import TestClient

from app import chat, turns, voice
from app.gemini import parse_heard
from app.main import app
from app.understand import PRODUCT_INDEX, canonical_product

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
    monkeypatch.setattr(chat, "_translate", lambda text: "")


def test_chat_saves_both_sides_and_manager_can_filter(memory_only):
    chat.MEMORY.clear()
    chat.record("s1", "anna-nagar", None, "दस किलो चावल", "ten kilo rice", "hi", "कितने दिन में?", "In how many days?", "hi", "collecting")
    chat.record("s2", "t-nagar", "ORD-9", "ok", "", "en", "Placed", "", "en", "placed")
    mine = chat.for_session("s1")
    assert [m["role"] for m in mine] == ["shopkeeper", "agent"]
    assert mine[0]["text_en"] == "ten kilo rice"
    assert {m["shop_code"] for m in chat.for_manager("t-nagar")} == {"t-nagar"}
    assert len(chat.for_manager(None, "ORD-9")) == 2
    assert chat.for_manager("anna-nagar", "ORD-9") == []


def test_a_text_turn_is_saved_and_the_manager_can_read_it_but_a_shop_cannot(memory_only):
    chat.MEMORY.clear()
    session = client.post("/v1/sessions", json={"shop_code": "anna-nagar"}).json()
    token = session["token"]
    turn = client.post("/v1/turns", json={"token": token, "text": "I want 10 kg rice", "client_turn_id": "c-1"}).json()
    assert turn["reply_text"]
    mine = client.get("/v1/chat", params={"token": token}).json()["messages"]
    assert [m["role"] for m in mine] == ["shopkeeper", "agent"]
    assert mine[0]["text"] == "I want 10 kg rice"
    assert client.get("/v1/chat/manager", params={"token": token}).status_code == 401
    manager = client.post("/v1/manager", json={"code": "desk-4821"}).json()["token"]
    seen = client.get("/v1/chat/manager", params={"token": manager, "shop_code": "anna-nagar"}).json()["messages"]
    assert len(seen) == 2


@pytest.mark.skipif(chat.settings.books_mode != "db", reason="needs BOOKS_MODE=db and Postgres")
def test_chat_is_written_to_postgres_and_read_back_by_the_manager(monkeypatch):
    monkeypatch.setattr(chat, "_translate", lambda text: "ten kilo rice (translated)")
    code = f"ORD-T{int(time.time())}"
    chat.record("db-s1", "kilpauk", code, "દસ કિલો ચોખા", "", "gu", "ઠીક છે", "", "gu", "placed")
    assert _wait_for(lambda: len(chat.for_manager("kilpauk", code)) == 2)
    assert _wait_for(lambda: all(r["text_en"] for r in chat.for_manager("kilpauk", code)))
    rows = chat.for_manager("kilpauk", code)
    assert [r["role"] for r in rows] == ["shopkeeper", "agent"]
    assert rows[0]["text"] == "દસ કિલો ચોખા"
    assert rows[0]["text_en"] == "ten kilo rice (translated)"  # English for a Gujarati line, added in the background
    assert rows[0]["order_code"] == code


def test_speak_stream_needs_a_session():
    assert client.post("/v1/speak/stream", json={"token": "nope", "text": "hi", "language": "en"}).status_code == 401


needs_gemini = pytest.mark.skipif(not voice.gemini_voice_ready(), reason="no Gemini key")


@needs_gemini
@pytest.mark.parametrize("language,text", [("en", "Ten kilo rice, tomorrow. Is that right?"), ("hi", "दस किलो चावल, कल तक। क्या यह सही है?"), ("gu", "દસ કિલો ચોખા, આવતીકાલે. સાચું છે?")])
def test_gemini_voice_streams_audio_in_every_language(language, text):
    voice._PCM_CACHE.clear()
    session = client.post("/v1/sessions", json={"shop_code": "anna-nagar"}).json()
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
