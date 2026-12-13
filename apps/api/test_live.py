"""The live WebSocket against the real Gemini Live model. Needs a key. Order rules run for real."""

import json
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import chat, live, voice
from app.main import app

pytestmark = pytest.mark.skipif(not voice.gemini_voice_ready(), reason="no Gemini key")
client = TestClient(app)


def _token(shop="anna-nagar"):
    return client.post("/v1/sessions", json={"shop_code": shop}).json()["token"]


def _collect(ws, until, seconds=25):
    """Read frames until until(msgs) is true. Returns json messages and audio bytes."""
    messages, audio = [], 0
    end = time.time() + seconds
    while time.time() < end and not until(messages, audio):
        frame = ws.receive()
        if frame.get("bytes"):
            audio += len(frame["bytes"])
        elif frame.get("text"):
            messages.append(json.loads(frame["text"]))
    return messages, audio


def test_rejects_a_bad_token():
    with pytest.raises(Exception):
        with client.websocket_connect("/v1/live?token=nope") as ws:
            ws.receive()


def test_typed_line_runs_the_order_rules_and_streams_spoken_audio():
    token = _token()
    with client.websocket_connect(f"/v1/live?token={token}") as ws:
        assert json.loads(ws.receive_text())["type"] == "ready"
        ws.send_text(json.dumps({"type": "text", "text": "I want ten kilo rice, tomorrow."}))
        started = time.perf_counter()
        messages, audio = _collect(ws, lambda m, a: any(x["type"] == "turn" for x in m) and a > 20000)
        took = time.perf_counter() - started
    turn = next(m for m in messages if m["type"] == "turn")
    print(f"typed -> phase={turn['phase']} reply='{turn['reply_text']}' audio={audio}B in {took:.1f}s")
    assert turn["phase"] == "awaiting_summary_yes"
    assert "10" in turn["reply_text"] and "rice" in turn["reply_text"].lower()
    assert audio > 20000
    mine = [m for m in chat.MEMORY if m["session_id"] == __import__("app.turns", fromlist=["x"])._session_id(token)]
    assert [m["role"] for m in mine][:2] == ["shopkeeper", "agent"]  # saved to the chat like any other turn


def test_real_speech_in_a_mixed_language_gets_a_reply():
    token = _token()
    try:
        speech = b"".join(voice.stream_pcm("I want ten kilo rice, और कल तक भेज दीजिए।", "en"))
    except Exception:
        pytest.skip("Gemini voice quota used up, cannot make the sample speech")
    pcm24 = np.frombuffer(speech, dtype="<i2").astype(np.float32)
    pcm16 = np.interp(np.arange(0, len(pcm24), 1.5), np.arange(len(pcm24)), pcm24).astype("<i2").tobytes()  # 24k to 16k
    silence = np.zeros(16000, dtype="<i2").tobytes()
    with client.websocket_connect(f"/v1/live?token={token}") as ws:
        assert json.loads(ws.receive_text())["type"] == "ready"
        step = 3200  # 100 ms
        for i in range(0, len(pcm16), step):
            ws.send_bytes(pcm16[i : i + step])
        for _ in range(12):
            ws.send_bytes(silence[:3200])
        started = time.perf_counter()
        messages, audio = _collect(ws, lambda m, a: any(x["type"] == "turn" for x in m) and a > 20000, seconds=40)
        took = time.perf_counter() - started
    turn = next((m for m in messages if m["type"] == "turn"), None)
    heard = [m["text"] for m in messages if m["type"] == "heard"]
    print(f"speech -> heard={heard[-1:] } turn={turn and (turn['phase'], turn['language'], turn['reply_text'])} audio={audio}B {took:.1f}s after speech")
    assert turn is not None, "the order step was never called"
    assert turn["language"] in ("hi", "en")
    assert audio > 20000


def test_talking_over_the_agent_cuts_it_off_and_takes_the_new_sentence():
    try:
        speech = b"".join(voice.stream_pcm("I want ten kilo rice, और कल तक भेज दीजिए।", "en"))
    except Exception:
        pytest.skip("Gemini voice quota used up, cannot make the interrupting clip")
    pcm24 = np.frombuffer(speech, dtype="<i2").astype(np.float32)
    pcm16 = np.interp(np.arange(0, len(pcm24), 1.5), np.arange(len(pcm24)), pcm24).astype("<i2").tobytes()
    token = _token("kilpauk")
    with client.websocket_connect(f"/v1/live?token={token}") as ws:
        assert json.loads(ws.receive_text())["type"] == "ready"
        ws.send_text(json.dumps({"type": "text", "text": "I want 5 kg dal tomorrow"}))
        _collect(ws, lambda m, a: a > 8000)  # the agent is now speaking
        for i in range(0, len(pcm16), 3200):
            ws.send_bytes(pcm16[i : i + 3200])
        for _ in range(12):
            ws.send_bytes(b"\x00" * 3200)
        messages, _ = _collect(ws, lambda m, a: sum(x["type"] == "turn" for x in m) >= 1, seconds=30)
    kinds = [m["type"] for m in messages]
    assert "interrupted" in kinds  # its own voice was cut when the shopkeeper spoke
    assert any(m["type"] == "turn" for m in messages)  # and the new sentence was taken
