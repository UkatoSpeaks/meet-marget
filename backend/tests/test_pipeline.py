import asyncio
import os

import pytest
from pydantic import ValidationError

from app.config import get_settings

# Fake keys only when there is no real .env, so settings load in CI. Setting them always would
# also hand the live scenario tests a fake key whenever both files are collected.
try:
    get_settings()
except ValidationError:
    os.environ.setdefault("DEEPGRAM_API_KEY", "test")
    os.environ.setdefault("GEMINI_API_KEY", "test")
from fastapi.testclient import TestClient

from app import main, pipeline
from app.models import Line, Session
from app.providers import llm
from app.providers.http import RateLimited

client = TestClient(main.app)
NO_LABELS = '{"labels": [], "new_facts": []}'


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_empty_transcript_skips_llm(monkeypatch):
    async def boom(*_):
        raise AssertionError("LLM must not be called for an empty transcript")

    monkeypatch.setattr(pipeline.margaret, "reply", boom)
    result = asyncio.run(pipeline.run_text_turn("   ", Session()))
    assert result.status == "empty" and result.reply == ""


def test_text_turn_sends_history_and_new_line(monkeypatch):
    seen = {}

    async def fake_chat(system, lines, json_mode=False, **_):
        if json_mode:
            return NO_LABELS, "gemini"
        seen["lines"] = lines
        return "I've had my shower, love.", "gemini"

    monkeypatch.setattr(llm, "chat", fake_chat)
    session = Session(transcript=[Line(role="student", text="Hi, I'm Sam."), Line(role="margaret", text="Hello Sam.")])
    result = asyncio.run(pipeline.run_text_turn("Shall we have a shower?", session))
    assert result.reply == "I've had my shower, love."
    assert [l.text for l in seen["lines"]][-1] == "Shall we have a shower?"
    assert len(session.transcript) == 2  # caller's session is not mutated


def test_gemini_429_without_groq_is_limit_reached(monkeypatch):
    async def limited(*_):
        raise RateLimited("gemini rate limited")

    monkeypatch.setattr(llm, "_gemini", limited)
    monkeypatch.setattr(get_settings(), "groq_api_key", None)
    with pytest.raises(llm.LimitReached):
        asyncio.run(llm.chat("sys", [Line(role="student", text="hi")]))


def test_gemini_429_with_groq_falls_back(monkeypatch):
    async def limited(*_):
        raise RateLimited("gemini rate limited")

    async def groq(*_):
        return "Groq Margaret"

    from pydantic import SecretStr

    monkeypatch.setattr(llm, "_gemini", limited)
    monkeypatch.setattr(llm, "_groq", groq)
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("x"))
    reply, provider = asyncio.run(llm.chat("sys", [Line(role="student", text="hi")]))
    assert provider == "groq"


def test_rejects_oversized_upload():
    big = b"0" * (main.MAX_AUDIO_BYTES + 1)
    r = client.post("/api/turn", files={"audio": ("a.webm", big, "audio/webm")}, data={"session": "{}"})
    assert r.status_code == 413


def test_rejects_bad_session():
    r = client.post("/api/turn", files={"audio": ("a.webm", b"x", "audio/webm")}, data={"session": "not json"})
    assert r.status_code == 422


def test_slow_gemini_switches_to_groq(monkeypatch):
    from pydantic import SecretStr

    async def slow(*_):
        await asyncio.sleep(10)

    async def groq(*_):
        return "Groq Margaret"

    monkeypatch.setattr(llm, "_gemini", slow)
    monkeypatch.setattr(llm, "_groq", groq)
    monkeypatch.setattr(llm, "GEMINI_HEDGE_SECONDS", 0.05)
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("x"))
    assert asyncio.run(llm.chat("sys", [Line(role="student", text="hi")])) == ("Groq Margaret", "groq")


def _groq_settings(monkeypatch, hedge=0.05):
    from pydantic import SecretStr

    monkeypatch.setattr(llm, "GEMINI_HEDGE_SECONDS", hedge)
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("x"))


def test_slow_gemini_still_wins_if_it_beats_groq(monkeypatch):
    cancelled = []

    async def gemini(*_):
        await asyncio.sleep(0.1)
        return "Gemini Margaret"

    async def groq(*_):
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.append("groq")
            raise

    async def run():
        result = await llm.chat("sys", [Line(role="student", text="hi")])
        await asyncio.sleep(0)  # let the cancellation land
        return result

    monkeypatch.setattr(llm, "_gemini", gemini)
    monkeypatch.setattr(llm, "_groq", groq)
    _groq_settings(monkeypatch)
    assert asyncio.run(run()) == ("Gemini Margaret", "gemini")
    assert cancelled == ["groq"]


def test_groq_failure_waits_for_slow_gemini(monkeypatch):
    from app.providers.http import ProviderError

    async def gemini(*_):
        await asyncio.sleep(0.15)
        return "Gemini Margaret"

    async def groq(*_):
        raise ProviderError("groq returned 500")

    monkeypatch.setattr(llm, "_gemini", gemini)
    monkeypatch.setattr(llm, "_groq", groq)
    _groq_settings(monkeypatch)
    assert asyncio.run(llm.chat("sys", [Line(role="student", text="hi")])) == ("Gemini Margaret", "gemini")


def test_both_failing_raises(monkeypatch):
    from app.providers.http import ProviderError

    async def bad(*_):
        raise ProviderError("down")

    monkeypatch.setattr(llm, "_gemini", bad)
    monkeypatch.setattr(llm, "_groq", bad)
    _groq_settings(monkeypatch)
    with pytest.raises(ProviderError):
        asyncio.run(llm.chat("sys", [Line(role="student", text="hi")]))


def test_audio_store_streams_chunks_to_every_reader(monkeypatch):
    from app import audio_store

    async def fake_stream():
        for c in (b"ab", b"cd"):
            await asyncio.sleep(0.01)
            yield c

    async def run():
        job = audio_store.get(audio_store.start(fake_stream()))
        first, second = await asyncio.gather(_collect(job.stream()), _collect(job.stream()))
        return first, second, job

    first, second, job = asyncio.run(run())
    assert first == second == b"abcd" and job.done and not job.failed


async def _collect(stream):
    return b"".join([c async for c in stream])


def test_unknown_audio_id_is_404():
    assert client.get("/api/audio/nope").status_code == 404


def test_trim_keeps_two_sentences_and_splits_run_together_replies():
    from app.margaret import trim

    run_together = "A quick splash at the sink will do, love. Then my tea.Sure thing, dear. Grab a basin."
    assert trim(run_together) == "A quick splash at the sink will do, love. Then my tea."
    assert trim("No thank you! I'm fine.") == "No thank you! I'm fine."
    assert trim("  Well, I suppose so  ") == "Well, I suppose so"


def test_trim_does_not_split_on_titles():
    from app.margaret import trim

    assert trim("Is Mrs. Brown coming? Dr. Patel said so. Then tea.") == "Is Mrs. Brown coming? Dr. Patel said so."
    assert trim("Mr. Ellis was my husband. Ms. Lee is lovely.Sure.") == "Mr. Ellis was my husband. Ms. Lee is lovely."
    assert trim("I had tea.Sure you did. Off you go.") == "I had tea. Sure you did."


def test_memory_slips_never_early_then_at_most_once_in_five():
    from app.margaret import slip_allowed

    assert not any(slip_allowed(t, 0) for t in (1, 2, 3))
    assert slip_allowed(4, 0)
    assert not any(slip_allowed(t, 4) for t in (5, 6, 7, 8))
    assert slip_allowed(9, 4)
    assert slip_allowed(9, 4, agitation=60) and not slip_allowed(9, 4, agitation=61)  # never when upset


def test_pipeline_records_slip_and_tells_the_prompt(monkeypatch):
    seen = {}

    async def fake_chat(system, lines, json_mode=False, **_):
        if json_mode:
            return NO_LABELS, "gemini"
        seen["system"] = system
        return "Is it Tuesday, love?", "gemini"

    monkeypatch.setattr(llm, "chat", fake_chat)
    monkeypatch.setattr(pipeline.random, "random", lambda: 0.0)  # always slip when allowed
    session = Session(transcript=[Line(role="student", text="hi"), Line(role="margaret", text="hello")] * 3)
    result = asyncio.run(pipeline.run_text_turn("How are you?", session))
    assert result.memory_slip in {"day", "time", "word"} and result.state.last_slip_turn == 4
    assert "memory slip" in seen["system"] and "name" in seen["system"]

    session.last_slip_turn = 4
    session.transcript += [Line(role="student", text="hi"), Line(role="margaret", text="hello")]
    result = asyncio.run(pipeline.run_text_turn("And now?", session))
    assert result.memory_slip == "" and result.state.last_slip_turn == 4
    assert "No memory slips" in seen["system"]


def _deepgram_fake(monkeypatch):
    from app.providers import tts

    async def fake(text, voice):
        yield b"deepgram"

    monkeypatch.setattr(tts.deepgram, "speak_stream", fake)
    return tts


def test_cartesia_failure_falls_back_to_deepgram(monkeypatch):
    from pydantic import SecretStr

    from app.providers.http import ProviderError

    tts = _deepgram_fake(monkeypatch)

    async def broken(text):
        raise ProviderError("cartesia-tts returned 402")
        yield b""

    monkeypatch.setattr(tts.cartesia, "speak_stream", broken)
    s = get_settings()
    monkeypatch.setattr(s, "tts_provider", "cartesia")
    monkeypatch.setattr(s, "cartesia_api_key", SecretStr("x"))
    monkeypatch.setattr(s, "cartesia_voice_id", "voice")
    assert asyncio.run(_collect(tts.margaret_stream("hi"))) == b"deepgram"


def test_cartesia_without_key_uses_deepgram(monkeypatch):
    tts = _deepgram_fake(monkeypatch)
    monkeypatch.setattr(get_settings(), "tts_provider", "cartesia")
    monkeypatch.setattr(get_settings(), "cartesia_api_key", None)
    assert asyncio.run(_collect(tts.margaret_stream("hi"))) == b"deepgram"


def _fake_llm(monkeypatch, check_reply, seen):
    """check_reply: the turn check's raw JSON, or an Exception to raise."""
    from app.providers.http import ProviderError

    async def fake_chat(system, lines, json_mode=False, **_):
        if json_mode:
            seen["checks"] = seen.get("checks", 0) + 1
            if isinstance(check_reply, Exception):
                raise check_reply
            return check_reply, "gemini"
        seen["system"] = system
        return "Well, hello.", "gemini"

    monkeypatch.setattr(llm, "chat", fake_chat)
    return ProviderError


def test_labels_move_state_and_facts_are_added(monkeypatch):
    seen = {}
    _fake_llm(
        monkeypatch,
        '{"labels": ["introduced_self", "asked_open_question", "invented_label"], "new_facts": ["The care worker\'s name is Priya."]}',
        seen,
    )
    r = asyncio.run(pipeline.run_text_turn("Hi Margaret, I'm Priya. How are you?", Session()))
    assert r.labels == ["introduced_self", "asked_open_question"]
    assert (r.state.trust, r.state.agitation) == (50, 12)  # +13 capped at +10
    assert r.state.facts == ["The care worker's name is Priya."]
    assert "Priya" in seen["system"]  # facts reach her prompt


def test_failed_turn_check_carries_on_without_labels(monkeypatch):
    from app.providers.http import ProviderError

    seen = {}
    _fake_llm(monkeypatch, ProviderError("down"), seen)
    r = asyncio.run(pipeline.run_text_turn("Hello", Session()))
    assert r.status == "ok" and r.reply == "Well, hello." and r.labels == [] and not r.check_ok
    assert (r.state.trust, r.state.agitation) == (40, 20)
    assert seen["checks"] == 2  # retried once


def test_bad_turn_check_json_carries_on(monkeypatch):
    seen = {}
    _fake_llm(monkeypatch, "not json", seen)
    r = asyncio.run(pipeline.run_text_turn("Hello", Session()))
    assert r.status == "ok" and not r.check_ok and seen["checks"] == 2


def test_locked_reasons_never_reach_the_prompt():
    from app.margaret import PROMPT, REASONS, turn_note
    from app.models import State

    texts = [r for _, r in REASONS]
    # Nothing told and nothing new: no reason text at all, whatever the trust.
    assert not any(r in turn_note(1, None, State(trust=100)) for r in texts)
    # One told, a second offered: exactly those two, never the third.
    note = turn_note(1, None, State(trust=70, reasons_shared=2), new_reason=True)
    assert texts[0] in note and texts[1] in note and texts[2] not in note
    assert not any(w in PROMPT.lower() for w in ("cold", "slipped", "embarrass"))


def test_new_reason_needs_trust_and_an_invitation_and_comes_one_at_a_time():
    from app.margaret import offers_new_reason
    from app.models import State

    ask = ["asked_open_question"]
    assert not offers_new_reason(State(trust=54), ask)  # first unlocks at 55
    assert offers_new_reason(State(trust=55), ask)
    assert offers_new_reason(State(trust=55), ["acknowledged_feeling"])
    assert not offers_new_reason(State(trust=90), ["offered_choice"])  # not invited
    assert not offers_new_reason(State(trust=60, reasons_shared=1), ask)  # second needs 65
    assert offers_new_reason(State(trust=75, reasons_shared=2), ask)
    assert not offers_new_reason(State(trust=75, reasons_shared=3), ask)
    assert not offers_new_reason(State(trust=90, agitation=85), ask)  # wants them gone


def test_pipeline_gives_at_most_one_new_reason_per_turn(monkeypatch):
    seen = {}
    _fake_llm(monkeypatch, '{"labels": ["acknowledged_feeling"], "new_facts": []}', seen)
    from app.margaret import REASONS

    r = asyncio.run(pipeline.run_text_turn("That sounds hard. What worries you?", Session(trust=90)))
    assert r.state.reasons_shared == 1
    assert REASONS[0][1] in seen["system"] and REASONS[1][1] not in seen["system"]


def test_mood_follows_behaviour_table():
    from app.margaret import mood
    from app.models import State

    consent = {"asked_consent": 1}
    assert "leave" in mood(State(trust=15))
    assert "leave" in mood(State(trust=60, agitation=85))
    assert "guarded" in mood(State(trust=40))
    assert "warming" in mood(State(trust=60, agitation=20))
    assert "may agree" not in mood(State(trust=80, agitation=20, label_counts=consent))  # must be above 80
    assert "may agree" not in mood(State(trust=90, agitation=40, label_counts=consent))  # must be calm
    assert "not asked your permission" in mood(State(trust=90, agitation=20))
    assert "may agree" in mood(State(trust=81, agitation=39, label_counts=consent))
    for s in (State(trust=60), State(trust=90), State(trust=90, agitation=45, label_counts=consent)):
        assert "Do not accept or suggest any kind of wash" in mood(s)


def test_already_had_one_at_most_twice():
    from app.margaret import already_said, turn_note

    said = [Line(role="margaret", text="I already had one this morning."), Line(role="student", text="ok")]
    assert already_said(said) == 1
    assert "Do not say that again" not in turn_note(2, None, times_said=1)
    assert already_said(said * 2 + [Line(role="margaret", text="I had a shower this morning, love.")]) == 3
    assert "Do not say that again" in turn_note(4, None, times_said=2)


def test_slip_note_describes_rather_than_scripts():
    from app.margaret import SLIPS, turn_note

    assert set(SLIPS) == {"day", "time", "word"}
    note = turn_note(5, "word")
    assert "First answer what they said" in note and '"' not in SLIPS["word"]


def test_out_of_character_refusals_become_puzzled_margaret():
    from app.margaret import PUZZLED, in_character

    for bad in [
        "I'm sorry, but I can't comply with that.",
        "I can’t comply with that request.",
        "As an AI, I don't take showers.",
        "I am a language model trained by Google.",
        "I'm an AI assistant, love.",
    ]:
        assert in_character(bad) in PUZZLED, bad
    for fine in ["I won't have a shower, dear.", "Computers! Helen has one of those.", "I'm just tired, love."]:
        assert in_character(fine) == fine


def test_session_numbers_are_clamped_not_rejected():
    s = Session.model_validate({"trust": 500, "agitation": -3, "last_slip_turn": 99, "label_counts": {"rushed": 2, "x": 1}})
    assert (s.trust, s.agitation, s.last_slip_turn, s.label_counts) == (100, 0, 25, {"rushed": 2})


def test_turn_check_handles_a_long_conversation(monkeypatch):
    seen = {}
    _fake_llm(monkeypatch, NO_LABELS, seen)
    long_session = Session(transcript=[Line(role="student", text="x" * 900), Line(role="margaret", text="y" * 900)] * 5)
    r = asyncio.run(pipeline.run_text_turn("Hello", long_session))
    assert r.check_ok


def test_turn_check_hedges_at_1s_with_its_own_groq_model(monkeypatch):
    from app import turn_check

    seen = {}

    async def fake_chat(system, lines, json_mode=False, **kw):
        seen.update(kw)
        return NO_LABELS, "gemini"

    monkeypatch.setattr(llm, "chat", fake_chat)
    asyncio.run(turn_check.check([], [], "hi"))
    assert seen["hedge_seconds"] == 1.0 and seen["groq_model"] == "openai/gpt-oss-120b"
    assert llm.GEMINI_HEDGE_SECONDS == 1.5  # Margaret's reply
