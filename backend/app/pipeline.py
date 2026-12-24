import random
import time

from app import audio_store, margaret
from app.models import Line, Session, Timings, TurnResult
from app.providers import deepgram, tts


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


async def run_text_turn(text: str, session: Session) -> TurnResult:
    """Text in, text out. No audio services, so tests can drive whole conversations."""
    text = text.strip()
    if not text:
        # Nothing heard: leave the session alone and skip the LLM.
        return TurnResult(status="empty")
    turn = sum(l.role == "student" for l in session.transcript) + 1
    slip = ""
    if margaret.slip_allowed(turn, session.last_slip_turn) and random.random() < margaret.SLIP_CHANCE:
        slip = random.choice(list(margaret.SLIPS))
    t = time.perf_counter()
    reply, provider = await margaret.reply(
        [*session.transcript, Line(role="student", text=text)], margaret.turn_note(turn, slip or None)
    )
    return TurnResult(
        status="ok",
        student_text=text,
        reply=reply,
        llm_provider=provider,
        memory_slip=slip,
        last_slip_turn=turn if slip else session.last_slip_turn,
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
        # Start TTS now so audio is already flowing when the browser asks for it.
        result.audio_id = audio_store.start(tts.margaret_stream(result.reply))
    result.timings.total_ms = _ms(start)
    return result
