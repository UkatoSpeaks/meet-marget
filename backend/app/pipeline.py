import base64
import time

from app import margaret
from app.config import get_settings
from app.models import Line, Session, Timings, TurnResult
from app.providers import deepgram


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


async def run_text_turn(text: str, session: Session) -> TurnResult:
    """Text in, text out. No audio services, so tests can drive whole conversations."""
    text = text.strip()
    if not text:
        # Nothing heard: leave the session alone and skip the LLM.
        return TurnResult(status="empty")
    t = time.perf_counter()
    reply, provider = await margaret.reply([*session.transcript, Line(role="student", text=text)])
    return TurnResult(
        status="ok",
        student_text=text,
        reply=reply,
        llm_provider=provider,
        timings=Timings(llm_ms=_ms(t)),
    )


async def run_turn(audio: bytes, content_type: str, session: Session) -> TurnResult:
    start = time.perf_counter()
    t = time.perf_counter()
    text, _words = await deepgram.transcribe(audio, content_type)
    stt_ms = _ms(t)

    result = await run_text_turn(text, session)
    result.timings.stt_ms = stt_ms
    if result.status == "ok":
        t = time.perf_counter()
        audio_out = await deepgram.speak(result.reply, get_settings().margaret_voice)
        result.timings.tts_ms = _ms(t)
        result.audio_b64 = base64.b64encode(audio_out).decode()
    result.timings.total_ms = _ms(start)
    return result
