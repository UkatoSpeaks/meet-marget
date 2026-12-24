import logging

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from app import pipeline
from app.config import get_settings
from app.models import MAX_TURNS, Session, TurnResult
from app.providers.http import ProviderError, RateLimited

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("meet-margaret")

MAX_AUDIO_BYTES = 2 * 1024 * 1024  # 30 s of Opus or AAC is ~0.5 MB

app = FastAPI(title="Meet Margaret")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/turn", response_model=TurnResult)
async def turn(audio: UploadFile = File(...), session: str = Form(...)) -> TurnResult:
    try:
        state = Session.model_validate_json(session)
    except ValidationError:
        raise HTTPException(422, "Invalid session") from None
    if sum(l.role == "student" for l in state.transcript) >= MAX_TURNS:
        raise HTTPException(409, "turn_limit")

    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Recording too large")
    if not data:
        return TurnResult(status="empty")
    content_type = (audio.content_type or "application/octet-stream").split(";")[0]

    try:
        result = await pipeline.run_turn(data, content_type, state)
    except RateLimited as e:  # includes LimitReached
        log.warning("turn failed: %s", e)
        raise HTTPException(429, "limit_reached") from None
    except ProviderError as e:
        log.warning("turn failed: %s", e)
        raise HTTPException(502, "provider_error") from None
    # Timings only: never log transcripts or audio.
    log.info("turn %s via %s %s", result.status, result.llm_provider or "-", result.timings.model_dump())
    return result
