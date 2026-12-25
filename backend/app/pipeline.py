import random
import time

from app import audio_store, distress, margaret, state_rules, turn_check
from app.models import MAX_FACTS, Line, Session, State, Timings, TurnResult
from app.providers import deepgram, tts


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


async def run_text_turn(text: str, session: Session, words: list[dict] | None = None) -> TurnResult:
    """Text in, text out. No audio services, so tests can drive whole conversations.

    words are Deepgram's word timings, for the speaking-speed rule; text-only turns have none.
    """
    text = text.strip()
    if not text:
        # Nothing heard: leave the session alone and skip the LLM.
        return TurnResult(status="empty")
    turn = sum(l.role == "student" for l in session.transcript) + 1

    t = time.perf_counter()
    check, _ = await turn_check.check(session.transcript, session.facts, text)
    check_ms = _ms(t)

    # The phrase list is instant code, so it adds nothing to the turn check's time.
    phrase, danger = distress.phrase_hit(text), distress.danger_hit(text)
    danger = danger or bool(check and check.danger)
    level = distress.combine(check.distress if check else None, phrase, danger)
    if level != "none":
        # Stop here: no Margaret, no state change, and the student's line stays out of her transcript.
        key = distress.message_key(level, danger)
        llm_hit = bool(check and (check.distress != "none" or check.danger))
        source = "both" if llm_hit and (phrase or danger) else "llm" if llm_hit else "phrases"
        return TurnResult(
            status="distress",
            student_text=text,
            labels=check.labels if check else [],
            check_ok=check is not None,
            distress=level,
            distress_source=source if check else f"{source}, check failed",
            trainer_message=distress.MESSAGES[key],
            trainer_audio=distress.AUDIO[key],
            timings=Timings(check_ms=check_ms),
        )

    labels = check.labels if check else []  # a failed check means no labels, never a stopped turn
    wpm = state_rules.words_per_minute(words or [])
    trust, agitation, counts = state_rules.apply(
        session.trust, session.agitation, session.label_counts, labels, wpm, len(words or [])
    )
    new_facts = [f for f in (check.new_facts if check else []) if f not in session.facts]
    state = State(
        trust=trust,
        agitation=agitation,
        label_counts=counts,
        facts=(session.facts + new_facts)[-MAX_FACTS:],
        last_slip_turn=session.last_slip_turn,
        reasons_shared=session.reasons_shared,
    )
    new_reason = margaret.offers_new_reason(state, labels)
    if new_reason:
        # shortcut: counts the reason as told once offered; check her reply if she often holds it back.
        state.reasons_shared += 1

    slip = ""
    if margaret.slip_allowed(turn, session.last_slip_turn, state.agitation) and random.random() < margaret.SLIP_CHANCE:
        slip = random.choice(list(margaret.SLIPS))
        state.last_slip_turn = turn
    t = time.perf_counter()
    reply, provider = await margaret.reply(
        [*session.transcript, Line(role="student", text=text)], margaret.turn_note(
            turn, slip or None, state, new_reason, margaret.already_said(session.transcript)
        ),
    )
    return TurnResult(
        status="ok",
        student_text=text,
        reply=reply,
        llm_provider=provider,
        labels=labels,
        check_ok=check is not None,
        memory_slip=slip,
        words_per_minute=round(wpm) if wpm else None,
        state=state,
        timings=Timings(check_ms=check_ms, llm_ms=_ms(t)),
    )


async def run_turn(audio: bytes, content_type: str, session: Session) -> TurnResult:
    start = time.perf_counter()
    t = time.perf_counter()
    text, words = await deepgram.transcribe(audio, content_type)
    stt_ms = _ms(t)

    result = await run_text_turn(text, session, words)
    result.timings.stt_ms = stt_ms
    if result.status == "ok":
        # Start TTS now so audio is already flowing when the browser asks for it.
        result.audio_id = audio_store.start(tts.margaret_stream(result.reply))
    result.timings.total_ms = _ms(start)
    return result
