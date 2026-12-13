import logging
import time
from datetime import date
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import live, turns, voice
from .config import settings
from .gemini import GeminiNotConfigured
from .erp_read import books
from .logging_config import configure_logging, log_event, request_id_var

configure_logging(settings.log_level)
logger = logging.getLogger("app.http")

app = FastAPI(title="Shop refill")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_log(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid4().hex
    token = request_id_var.set(request_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("request.failed", extra={"fields": {"method": request.method, "path": request.url.path}})
        request_id_var.reset(token)
        raise
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    log_event(
        logger,
        "request.done",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        elapsed_ms=elapsed_ms,
    )
    response.headers["x-request-id"] = request_id
    request_id_var.reset(token)
    return response


@app.exception_handler(NotImplementedError)
async def not_built(request: Request, exc: NotImplementedError):
    logger.error("not_built", extra={"fields": {"path": request.url.path, "detail": str(exc)}})
    return JSONResponse(status_code=501, content={"detail": str(exc)})


class SessionIn(BaseModel):
    shop_code: str


class TokenIn(BaseModel):
    token: str


class ManagerIn(BaseModel):
    code: str


class TurnIn(BaseModel):
    token: str
    text: str
    client_turn_id: str
    confirm_on: date | None = None


class SpeakIn(BaseModel):
    token: str
    text: str
    language: str = "en"


@app.get("/health")
def health():
    log_event(
        logger,
        "health",
        books_mode=settings.books_mode,
        gemini_configured=settings.gemini_configured,
    )
    return {
        "ok": True,
        "books_mode": settings.books_mode,
        "gemini_configured": settings.gemini_configured,
    }


@app.post("/v1/sessions")
def create_session(body: SessionIn):
    try:
        return turns.open_session(body.shop_code)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown shop") from None


@app.get("/v1/sessions/current")
def current(token: str):
    try:
        return turns.current_session(token)
    except KeyError:
        raise HTTPException(status_code=401, detail="Tap the shop again") from None
    except TimeoutError:
        raise HTTPException(status_code=401, detail="Idle for 30 minutes. Tap the shop again") from None


@app.post("/v1/sessions/new-order")
def another_order(body: TokenIn):
    try:
        return turns.new_order(body.token)
    except KeyError:
        raise HTTPException(status_code=401, detail="Tap the shop again") from None
    except TimeoutError:
        raise HTTPException(status_code=401, detail="Idle for 30 minutes. Tap the shop again") from None


@app.post("/v1/manager")
def manager_session(body: ManagerIn):
    try:
        return turns.open_manager(body.code)
    except KeyError:
        raise HTTPException(status_code=401, detail="That manager code is not recognised") from None


@app.get("/v1/erp")
def erp_snapshot(token: str | None = None):
    if not token or not turns.manager_live(token):
        raise HTTPException(status_code=401, detail="Manager code required")
    return books()


@app.post("/v1/turns")
def turn(body: TurnIn):
    try:
        return turns.take_turn(body.token, body.text, body.client_turn_id, body.confirm_on)
    except KeyError:
        raise HTTPException(status_code=401, detail="Tap the shop again") from None
    except TimeoutError:
        raise HTTPException(status_code=401, detail="Idle for 30 minutes. Tap the shop again") from None


@app.post("/v1/speak")
def speak(body: SpeakIn):
    try:
        turns.current_session(body.token)
    except KeyError:
        raise HTTPException(status_code=401, detail="Tap the shop again") from None
    except TimeoutError:
        raise HTTPException(status_code=401, detail="Idle for 30 minutes. Tap the shop again") from None
    audio = voice.synthesize(body.text, body.language)
    if not audio:
        raise HTTPException(status_code=422, detail="Nothing to say")
    return Response(content=audio, media_type="audio/mpeg")


@app.post("/v1/speak/stream")
def speak_stream(body: SpeakIn):
    """Raw 16-bit mono PCM at 24 kHz, sent as Gemini makes it. The browser plays it while it arrives."""
    try:
        turns.current_session(body.token)
    except KeyError:
        raise HTTPException(status_code=401, detail="Tap the shop again") from None
    except TimeoutError:
        raise HTTPException(status_code=401, detail="Idle for 30 minutes. Tap the shop again") from None
    if not voice.gemini_voice_available() and not voice.is_cached(body.text, body.language):
        raise HTTPException(status_code=503, detail="Gemini voice is busy")  # the browser then uses /v1/speak
    pieces = voice.stream_pcm(body.text, body.language)
    try:
        first = next(pieces)
    except StopIteration:
        raise HTTPException(status_code=422, detail="Nothing to say") from None
    except Exception:
        logger.exception("voice.stream_failed")
        raise HTTPException(status_code=502, detail="Voice failed") from None

    def body_iter():
        yield first
        try:
            yield from pieces
        except Exception:
            logger.exception("voice.stream_cut")

    return StreamingResponse(
        body_iter(),
        media_type="application/octet-stream",
        headers={"X-Sample-Rate": str(voice.SAMPLE_RATE), "Cache-Control": "no-store"},
    )


@app.websocket("/v1/live")
async def live_voice(ws: WebSocket, token: str):
    await live.serve(ws, token)


@app.get("/v1/chat")
def my_chat(token: str):
    try:
        return {"messages": turns.chat_for(token)}
    except KeyError:
        raise HTTPException(status_code=401, detail="Tap the shop again") from None
    except TimeoutError:
        raise HTTPException(status_code=401, detail="Idle for 30 minutes. Tap the shop again") from None


@app.get("/v1/chat/manager")
def manager_chat(token: str, shop_code: str | None = None, order_code: str | None = None, limit: int = 200):
    try:
        return {"messages": turns.chat_for_manager(token, shop_code, order_code, limit)}
    except KeyError:
        raise HTTPException(status_code=401, detail="Manager code required") from None


@app.on_event("startup")
def warm_up() -> None:
    import threading

    from .gemini import warm_up as warm_gemini

    threading.Thread(target=warm_gemini, daemon=True).start()
    threading.Thread(target=voice.prewarm, daemon=True).start()


@app.post("/v1/turns/audio")
async def turn_audio(
    token: str = Form(...),
    client_turn_id: str = Form(...),
    audio: UploadFile = File(...),
    confirm_on: date | None = Form(None),
):
    payload = await audio.read()
    try:
        return turns.take_audio_turn(token, payload, audio.content_type or "audio/webm", client_turn_id, confirm_on)
    except GeminiNotConfigured:
        raise HTTPException(status_code=503, detail="Add GEMINI_API_KEY to .env and restart the API.") from None
    except KeyError:
        raise HTTPException(status_code=401, detail="Tap the shop again") from None
    except TimeoutError:
        raise HTTPException(status_code=401, detail="Idle for 30 minutes. Tap the shop again") from None


DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


def _mount_site() -> None:
    if not (DIST / "index.html").is_file():
        return
    assets = DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/")
    def home():
        return FileResponse(DIST / "index.html")

    @app.get("/{full_path:path}")
    def site(full_path: str):
        if full_path == "health" or full_path.startswith("v1/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (DIST / full_path).resolve()
        root = DIST.resolve()
        if candidate.is_file() and (candidate == root or root in candidate.parents):
            return FileResponse(candidate)
        return FileResponse(DIST / "index.html")


_mount_site()
