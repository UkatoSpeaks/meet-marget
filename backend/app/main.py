import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from app import audio_store, cost, credits, feedback, pipeline, usage
from app.config import get_settings
from app.models import MAX_TURNS, Session, TurnResult
from app.providers import http
from app.providers.http import ProviderError, RateLimited

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("meet-margaret")

MAX_AUDIO_BYTES = 2 * 1024 * 1024  # 30 s of Opus or AAC is ~0.5 MB
limiter = usage.Limiter(per_day=get_settings().max_turns_per_day)
feedback_limiter = usage.Limiter(per_day=None, per_ip_per_hour=usage.FEEDBACK_PER_IP_PER_HOUR)


@asynccontextmanager
async def lifespan(_: FastAPI):
    http.client()  # one keep-alive client for every provider, created once at startup
    credits.load()  # our credit counts from before the restart
    checker = asyncio.create_task(credits.run_forever())  # every 10 minutes, never on a turn
    yield
    checker.cancel()
    credits.save()
    await http.close()


app = FastAPI(title="Meet Margaret", lifespan=lifespan)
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
async def turn(request: Request, audio: UploadFile = File(...), session: str = Form(...)) -> TurnResult:
    try:
        state = Session.model_validate_json(session)
    except ValidationError:
        raise HTTPException(422, "Invalid session") from None
    if sum(l.role == "student" for l in state.transcript) >= MAX_TURNS:
        raise HTTPException(409, "turn_limit")
    # Checked before any paid call, and counted whether or not the turn then succeeds.
    if not limiter.allow(usage.client_ip(request)):
        log.warning("turn refused: usage limit")  # no IP in the log
        raise HTTPException(429, "usage_limit")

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


@app.post("/api/feedback", response_model=feedback.Report)
async def feedback_route(request: Request, session: Session) -> feedback.Report:
    if not feedback_limiter.allow(usage.client_ip(request)):
        log.warning("feedback refused: usage limit")  # no IP in the log
        raise HTTPException(429, "usage_limit")
    uses = cost.start()
    try:
        result = await feedback.report(session)
    except RateLimited as e:
        log.warning("feedback failed: %s", e)
        raise HTTPException(429, "limit_reached") from None
    except ProviderError as e:
        log.warning("feedback failed: %s", e)
        raise HTTPException(502, "provider_error") from None
    result.cost = cost.summarise(uses)
    log.info("feedback via %s", result.provider or "- (too short)")
    return result


@app.get("/api/credits", response_model=credits.Status)
async def credit_status() -> credits.Status:
    """The last background check, for ?debug=1. Never triggers a check itself."""
    return credits.status


@app.get("/api/audio/{audio_id}")
async def audio(audio_id: str) -> Response:
    job = audio_store.get(audio_id)
    if job is None:
        raise HTTPException(404, "Audio expired")
    await job.first_chunk()
    if job.failed and not job.chunks:
        raise HTTPException(502, "provider_error")
    headers = {"Cache-Control": "no-store"}
    if job.done:  # already complete (e.g. Safari's second request): send it whole with a length
        return Response(b"".join(job.chunks), media_type="audio/mpeg", headers=headers)
    return StreamingResponse(job.stream(), media_type="audio/mpeg", headers=headers)
