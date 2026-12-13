"""Hands-free talking over a WebSocket, with Gemini Live doing the hearing and the speaking.

The order rules stay in turns.take_turn. Gemini never makes up a price: it hears the shopkeeper,
hands the words to the order_step tool, and says back exactly what the server returns.

Browser to server:  binary frames = 16-bit mono PCM at 16 kHz.  JSON {"type":"text","text":"..."} for typed lines.
Server to browser:  binary frames = 16-bit mono PCM at 24 kHz.  JSON {"type":"turn"|"heard"|"said"|"interrupted"|"error"|"ready"}.
"""

import asyncio
import json
import logging
import time
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect

from . import turns
from .config import settings
from .logging_config import log_event

logger = logging.getLogger("app.live")

IN_RATE = 16000
OUT_RATE = 24000

INSTRUCTION = """
You are the voice of a warehouse taking a shop refill order, talking with a shopkeeper in a busy, noisy shop.
The shopkeeper may speak any language, such as English, Hindi, Tamil, Telugu, Kannada, Malayalam, Gujarati, Marathi, Bengali, Punjabi, Odia, Urdu. They may switch language in the middle of a sentence.
For EVERY thing the shopkeeper says to you, call order_step once with their words, written in the language and script they spoke. Do not translate. Do not answer on your own.
Write numbers as digits in what you send, for example 10 and not ten, and 2 days and not two days.
Then say the reply text that order_step returns, word for word, in the language of that text. Do not add, change, or explain anything. Never say a price that is not in the returned text.
Ignore background chatter, radio, TV, horns and other people. Only the closest, loudest voice is the shopkeeper. If you hear only noise or you are unsure, do not call order_step and do not speak.
A muffled or unclear yes is not a yes. If it is unclear, say nothing. The shopkeeper will repeat.
"""


def _types():
    from google.genai import types

    return types


def _config():
    types = _types()
    tool = types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="order_step",
                description="Send what the shopkeeper just said. Returns the exact reply to speak back.",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={"said": types.Schema(type="STRING", description="Their words, in the language and script spoken, numbers as digits")},
                    required=["said"],
                ),
            )
        ]
    )
    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=INSTRUCTION,
        tools=[tool],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=settings.gemini_tts_voice))
        ),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                prefix_padding_ms=120,
                silence_duration_ms=500,
            )
        ),
    )


async def _send(ws: WebSocket, payload: dict) -> None:
    await ws.send_text(json.dumps(payload, default=str))


def _run_step(token: str, said: str) -> dict:
    return turns.take_turn(token, said, uuid4().hex)


async def serve(ws: WebSocket, token: str) -> None:
    """One live conversation for one signed-in till."""
    try:
        turns.current_session(token)
    except (KeyError, TimeoutError):
        await ws.close(code=4401)
        return
    if not settings.gemini_configured:
        await ws.close(code=4503)
        return
    await ws.accept()

    from .gemini import _client

    types = _types()
    started = time.perf_counter()
    try:
        async with _client().aio.live.connect(model=settings.gemini_live_model, config=_config()) as session:
            await _send(ws, {"type": "ready", "in_rate": IN_RATE, "out_rate": OUT_RATE})
            log_event(logger, "live.open", connect_ms=round((time.perf_counter() - started) * 1000, 1), model=settings.gemini_live_model)
            await asyncio.gather(_from_browser(ws, session, types), _from_gemini(ws, session, token))
    except WebSocketDisconnect:
        pass
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.exception("live.failed")
        try:
            await _send(ws, {"type": "error", "detail": "The live voice stopped. Tap to start it again."})
        except Exception:
            pass
        del error
    finally:
        log_event(logger, "live.close", seconds=round(time.perf_counter() - started, 1))
        try:
            await ws.close()
        except Exception:
            pass


async def _from_browser(ws: WebSocket, session, types) -> None:
    while True:
        message = await ws.receive()
        if message["type"] == "websocket.disconnect":
            raise WebSocketDisconnect()
        data = message.get("bytes")
        if data:
            await session.send_realtime_input(audio=types.Blob(data=data, mime_type=f"audio/pcm;rate={IN_RATE}"))
            continue
        text = message.get("text")
        if not text:
            continue
        try:
            body = json.loads(text)
        except ValueError:
            continue
        if body.get("type") == "text" and str(body.get("text", "")).strip():
            await session.send_client_content(
                turns=types.Content(role="user", parts=[types.Part(text=str(body["text"])[:500])]),
                turn_complete=True,
            )
        elif body.get("type") == "audio_end":
            await session.send_realtime_input(audio_stream_end=True)


async def _from_gemini(ws: WebSocket, session, token: str) -> None:
    types = _types()
    heard = ""
    said = ""
    while True:  # receive() ends after each turn, so ask again
        async for message in session.receive():
            if message.tool_call:
                responses = []
                for call in message.tool_call.function_calls or []:
                    args = dict(call.args or {})
                    spoken = str(args.get("said") or "").strip()
                    started = time.perf_counter()
                    try:
                        reply = await asyncio.to_thread(_run_step, token, spoken) if spoken else None
                    except (KeyError, TimeoutError):
                        await _send(ws, {"type": "error", "detail": "The till slept. Sign in again.", "code": 401})
                        raise WebSocketDisconnect()
                    log_event(logger, "live.step", logic_ms=round((time.perf_counter() - started) * 1000, 1), said=spoken)
                    if reply is None:
                        out = {"reply": "Say that again.", "note": "Nothing was heard."}
                    else:
                        await _send(ws, {"type": "turn", **reply})
                        out = {"reply": reply["reply_text"], "language": reply.get("language", "en")}
                    responses.append(types.FunctionResponse(id=call.id, name=call.name, response=out))
                if responses:
                    await session.send_tool_response(function_responses=responses)
                continue
            content = message.server_content
            if not content:
                continue
            if content.interrupted:
                await _send(ws, {"type": "interrupted"})
            if content.model_turn:
                for part in content.model_turn.parts or []:
                    if part.inline_data and part.inline_data.data:
                        await ws.send_bytes(part.inline_data.data)
            if content.input_transcription and content.input_transcription.text:
                heard += content.input_transcription.text
                await _send(ws, {"type": "heard", "text": heard.strip()})
            if content.output_transcription and content.output_transcription.text:
                said += content.output_transcription.text
            if content.turn_complete:
                if said.strip():
                    await _send(ws, {"type": "said", "text": said.strip()})
                heard = ""
                said = ""
