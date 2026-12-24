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

    async def fake_chat(system, lines):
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


def test_pipeline_records_slip_and_tells_the_prompt(monkeypatch):
    seen = {}

    async def fake_chat(system, lines):
        seen["system"] = system
        return "Is it Tuesday, love?", "gemini"

    monkeypatch.setattr(llm, "chat", fake_chat)
    monkeypatch.setattr(pipeline.random, "random", lambda: 0.0)  # always slip when allowed
    session = Session(transcript=[Line(role="student", text="hi"), Line(role="margaret", text="hello")] * 3)
    result = asyncio.run(pipeline.run_text_turn("How are you?", session))
    assert result.memory_slip in {"day", "time", "repeat"} and result.last_slip_turn == 4
    assert "memory slip" in seen["system"] and "name" in seen["system"]

    session.last_slip_turn = 4
    session.transcript += [Line(role="student", text="hi"), Line(role="margaret", text="hello")]
    result = asyncio.run(pipeline.run_text_turn("And now?", session))
    assert result.memory_slip == "" and result.last_slip_turn == 4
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
