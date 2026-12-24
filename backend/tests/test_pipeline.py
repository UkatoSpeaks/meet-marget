import asyncio
import os

# Fake keys so settings load without a real .env; no test here touches the network.
os.environ.setdefault("DEEPGRAM_API_KEY", "test")
os.environ.setdefault("GEMINI_API_KEY", "test")

import pytest
from fastapi.testclient import TestClient

from app import main, pipeline
from app.config import get_settings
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
