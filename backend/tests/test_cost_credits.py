import asyncio
import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app import cost, credits, main, pipeline
from app.config import get_settings
from app.models import Session
from app.providers import llm, tts


@pytest.fixture(autouse=True)
def fresh_credits(monkeypatch, tmp_path):
    monkeypatch.setattr(credits, "used", {"deepgram_usd": 0.0, "cartesia_chars": 0})
    monkeypatch.setattr(credits, "status", credits.Status())
    monkeypatch.setattr(credits, "_warned", {})

    async def no_api():
        return None  # the real key has no billing:read scope; tests never call Deepgram

    monkeypatch.setattr(credits, "_deepgram_balance", no_api)
    s = get_settings()
    monkeypatch.setattr(s, "deepgram_credit_usd", 200.0)
    monkeypatch.setattr(s, "cartesia_monthly_credits", 20000)
    monkeypatch.setattr(s, "cartesia_low_credit_fallback", True)
    monkeypatch.setattr(s, "cartesia_credits_used", 0)
    monkeypatch.setattr(s, "deepgram_usd_used", 0.0)
    monkeypatch.setattr(s, "credit_counts_file", tmp_path / "credit_counts.json")  # never the real file
    # Whatever voice .env picks, tests start from the default; the Cartesia tests switch it themselves.
    monkeypatch.setattr(s, "tts_provider", "deepgram")
    monkeypatch.setattr(s, "margaret_voice", "aura-2-theia-en")


def test_cost_by_service_at_paid_prices():
    uses = cost.start()
    cost.record_llm("gemini-3.5-flash-lite", 1_000_000, 100_000)  # 0.30 + 0.25
    cost.record_llm("openai/gpt-oss-120b", 1_000_000, 1_000_000)  # 0.33 + 0.71
    cost.record_stt(60)  # one minute
    uses.append(cost.tts_use(1000, "cartesia"))
    uses.append(cost.tts_use(1000, cost.tts_price_key("deepgram", "aura-2-theia-en")))
    assert cost.summarise(uses) == {
        "Gemini": 0.55,
        "Groq": 1.04,
        "Deepgram speech-to-text": 0.0043,
        "Cartesia text-to-speech": 0.05,
        "Deepgram text-to-speech": 0.03,
    }
    assert cost.tts_price_key("deepgram", "flux-tegan-en") == "flux"


def test_gemini_records_its_real_token_counts(monkeypatch):
    class Fake:
        def json(self):
            return {
                "candidates": [{"content": {"parts": [{"text": "Hello"}]}}],
                "usageMetadata": {"promptTokenCount": 2000, "candidatesTokenCount": 30, "thoughtsTokenCount": 10},
            }

    async def fake_post(*_, **__):
        return Fake()

    monkeypatch.setattr(llm, "post", fake_post)

    async def run():
        uses = cost.start()
        await llm._gemini("sys", [], "gemini-3.5-flash-lite")
        return uses

    (use,) = asyncio.run(run())
    assert use.service == "Gemini" and use.usd == pytest.approx((2000 * 0.30 + 40 * 2.50) / 1e6)


def _run_check():
    return asyncio.run(credits.check())


def test_warnings_at_50_20_and_5_percent_each_logged_once(caplog):
    caplog.set_level(logging.INFO, logger="app.credits")
    seen = []
    for chars in (8000, 9000, 12000, 16500, 16600, 19100):  # 60%, 55%, 40%, 17.5%, 17%, 4.5% left
        credits.used["cartesia_chars"] = chars
        c = _run_check().credits[1]
        seen.append((c.percent, c.warning, c.source))
    assert seen == [
        (60.0, None, "estimate"), (55.0, None, "estimate"), (40.0, 50, "estimate"),
        (17.5, 20, "estimate"), (17.0, 20, "estimate"), (4.5, 5, "estimate"),
    ]
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING and "Cartesia credit" in r.getMessage()]
    assert len([w for w in warnings if "at or below 50%" in w]) == 1
    assert len([w for w in warnings if "at or below 20%" in w]) == 1  # not again at 17%
    assert any("switches to Deepgram" in w for w in warnings)
    assert any("(estimate)" in r.getMessage() for r in caplog.records)


def test_amount_left_and_sessions_estimate():
    credits.used["deepgram_usd"] = 150.0
    credits.used["cartesia_chars"] = 9000
    deepgram, cartesia = _run_check().credits
    assert (deepgram.left, deepgram.units, deepgram.percent, deepgram.warning) == (50.0, "USD", 25.0, 50)
    assert deepgram.sessions == int(50 / cost.typical_deepgram_session_usd("aura-2"))
    assert (cartesia.left, cartesia.sessions) == (11000, 11000 // cost.TYPICAL_CARTESIA_SESSION_CREDITS)


def test_real_deepgram_balance_is_used_when_the_key_allows(monkeypatch):
    async def api():
        return 30.0

    monkeypatch.setattr(credits, "_deepgram_balance", api)
    deepgram = _run_check().credits[0]
    assert (deepgram.left, deepgram.source, deepgram.warning) == (30.0, "api", 20)


def _cartesia_settings(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "tts_provider", "cartesia")
    monkeypatch.setattr(s, "cartesia_api_key", SecretStr("x"))
    monkeypatch.setattr(s, "cartesia_voice_id", "voice")


def test_at_5_percent_margaret_moves_to_deepgram(monkeypatch):
    _cartesia_settings(monkeypatch)
    assert tts.provider_now() == "cartesia"
    credits.used["cartesia_chars"] = 19100
    _run_check()
    assert credits.status.cartesia_switched and tts.provider_now() == "deepgram"


def test_switch_can_be_turned_off(monkeypatch):
    _cartesia_settings(monkeypatch)
    monkeypatch.setattr(get_settings(), "cartesia_low_credit_fallback", False)
    credits.used["cartesia_chars"] = 19900
    _run_check()
    assert tts.provider_now() == "cartesia"


def test_turns_never_check_credits_but_do_carry_cost(monkeypatch):
    async def no_check():
        raise AssertionError("credits are checked in the background, never on a turn")

    monkeypatch.setattr(credits, "check", no_check)

    async def transcribe(audio, content_type):
        cost.record_stt(6)
        return "Hello Margaret", []

    async def chat(system, lines, json_mode=False, **_):
        cost.record_llm("gemini-3.5-flash-lite", 1000, 20)
        return ('{"labels": []}' if json_mode else "Hello, dear."), "gemini"

    async def silent(text):
        yield b""

    monkeypatch.setattr(pipeline.deepgram, "transcribe", transcribe)
    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(pipeline.tts, "margaret_stream", silent)
    r = asyncio.run(pipeline.run_turn(b"x", "audio/webm", Session()))
    assert set(r.cost) == {"Deepgram speech-to-text", "Gemini", "Deepgram text-to-speech"}
    assert credits.used["deepgram_usd"] == pytest.approx(cost.deepgram_usd(r.cost))


def test_credits_endpoint_serves_the_cached_check():
    credits.used["cartesia_chars"] = 10000
    _run_check()
    body = TestClient(main.app).get("/api/credits").json()
    assert body["checked"] and body["credits"][1]["percent"] == 50.0


def test_restart_keeps_our_counts():
    credits.add_cartesia(1234)
    credits.add_deepgram(1.5)
    _run_check()  # each check saves
    credits.used.update(deepgram_usd=0.0, cartesia_chars=0)  # what a fresh process starts with
    credits.load()
    assert credits.used == {"deepgram_usd": 1.5, "cartesia_chars": 1234}


def test_broken_or_missing_counts_file_starts_from_zero():
    credits.load()  # missing
    assert credits.used == {"deepgram_usd": 0.0, "cartesia_chars": 0}
    get_settings().credit_counts_file.write_text("not json")
    credits.load()
    assert credits.used == {"deepgram_usd": 0.0, "cartesia_chars": 0}


def test_starting_amounts_already_used_are_subtracted(monkeypatch):
    monkeypatch.setattr(get_settings(), "cartesia_credits_used", 5000)
    monkeypatch.setattr(get_settings(), "deepgram_usd_used", 20.0)
    credits.used["cartesia_chars"] = 1000
    deepgram, cartesia = _run_check().credits
    assert cartesia.left == 14000 and deepgram.left == 180.0
    assert cartesia.sessions == 14000 // 2000  # 2,000 characters per session assumed
