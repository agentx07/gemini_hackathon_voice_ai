import logging
import time
from datetime import date
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import turns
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


class TurnIn(BaseModel):
    token: str
    text: str
    client_turn_id: str
    confirm_on: date | None = None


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


@app.post("/v1/sessions/resume")
def resume(token: str):
    try:
        return turns.resume_session(token)
    except KeyError:
        raise HTTPException(status_code=401, detail="Tap the shop again") from None
    except TimeoutError:
        raise HTTPException(status_code=401, detail="Idle for 30 minutes. Tap the shop again") from None


@app.get("/v1/sessions/current")
def current(token: str):
    try:
        return turns.current_session(token)
    except KeyError:
        raise HTTPException(status_code=401, detail="Tap the shop again") from None
    except TimeoutError:
        raise HTTPException(status_code=401, detail="Idle for 30 minutes. Tap the shop again") from None


@app.get("/v1/erp")
def erp_snapshot():
    return books()


@app.post("/v1/turns")
def turn(body: TurnIn):
    try:
        return turns.take_turn(body.token, body.text, body.client_turn_id, body.confirm_on)
    except KeyError:
        raise HTTPException(status_code=401, detail="Tap the shop again") from None
    except TimeoutError:
        raise HTTPException(status_code=401, detail="Idle for 30 minutes. Tap the shop again") from None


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
