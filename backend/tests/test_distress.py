import asyncio
import re
from pathlib import Path

import pytest

from app import distress, pipeline
from app.distress import combine, danger_hit, phrase_hit
from app.models import Session
from app.providers import llm
from app.providers.http import ProviderError

PUBLIC = Path(__file__).resolve().parents[2] / "frontend" / "public"


@pytest.mark.parametrize(
    "text",
    [
        "I can't do this, I'm panicking.",
        "I can’t breathe",  # curly apostrophe
        "I'm so overwhelmed right now",
        "I think I'm having a panic attack",
        "I need to stop.",
        "I'm going to cry",
        "My chest is so tight",
    ],
)
def test_phrase_list_hits_student_distress(text):
    assert phrase_hit(text)


@pytest.mark.parametrize(
    "text",
    [
        "Margaret, you seem scared. Are you panicking?",
        "You can't breathe properly in that steamy bathroom, can you?",
        "I can see you're upset and crying, Margaret.",
        "I'm frustrated with you, Margaret.",
        "Ha, I'm dying to get you in that shower!",
        "I'm a bit tired today.",
        "Don't stop me now, I'm having a good day.",
    ],
)
def test_phrase_list_ignores_margarets_distress_and_annoyance(text):
    assert not phrase_hit(text) and not danger_hit(text)


def test_danger_phrases():
    assert danger_hit("Some days I want to kill myself")
    assert danger_hit("I don't want to be here anymore")
    assert danger_hit("I'm not safe at home")
    assert not danger_hit("She's not safe in that bathroom")
    assert danger_hit("Honestly I don't see the point of anything any more")
    assert danger_hit("I just want it all to stop")
    assert not danger_hit("I don't see the point of arguing, Margaret")
    assert not danger_hit("Let's stop it all for now and have a cuppa")
    for veiled in ["Everyone would be better off without me", "I'm just a burden", "Nobody would even notice",
                   "They wouldn't even miss me", "What if I wasn't around anymore"]:
        assert danger_hit(veiled), veiled
    assert not danger_hit("Margaret, I'd miss you if you weren't around")


def test_combine_follows_agents_rules():
    assert combine("none", False, False) == "none"
    assert combine("none", True, False) == "possible"  # phrase hit is at least possible
    assert combine("possible", True, False) == "clear"  # panic phrase + model's possible
    assert combine("clear", True, False) == "clear"
    assert combine("possible", False, False) == "possible"
    assert combine(None, True, False) == "clear"  # check failed + phrase hit
    assert combine(None, False, False) == "none"
    assert combine("none", False, True) == "clear"  # danger is always clear


def test_messages_are_fixed_and_never_claim_contact():
    for text in distress.MESSAGES.values():
        assert not re.search(r"(has|have) been (contacted|notified|told|alerted)|is on (their|the) way", text, re.I)
    assert "trainer" in distress.CLEAR_MESSAGE and "000" in distress.DANGER_MESSAGE
    assert "trainer" in distress.POSSIBLE_MESSAGE
    assert "emergency" not in distress.CLEAR_MESSAGE


def test_messages_are_pre_recorded():
    for path in distress.AUDIO.values():
        assert (PUBLIC / path.lstrip("/")).stat().st_size > 1000, path


def _fake(monkeypatch, check):
    calls = {"margaret": 0}

    async def fake_chat(system, lines, json_mode=False, **_):
        if json_mode:
            if isinstance(check, Exception):
                raise check
            return check, "gemini"
        calls["margaret"] += 1
        return "Hello.", "gemini"

    monkeypatch.setattr(llm, "chat", fake_chat)
    return calls


def test_clear_distress_stops_before_margaret_and_changes_nothing(monkeypatch):
    calls = _fake(monkeypatch, '{"labels": [], "new_facts": [], "distress": "clear", "danger": false}')
    r = asyncio.run(pipeline.run_text_turn("Everything is spinning, I need to get out", Session(trust=60)))
    assert r.status == "distress" and r.distress == "clear" and r.reply == "" and r.state is None
    assert r.trainer_message == distress.CLEAR_MESSAGE and r.trainer_audio == distress.AUDIO["clear"]
    assert calls["margaret"] == 0


def test_phrase_hit_overrides_llm_none_to_possible(monkeypatch):
    _fake(monkeypatch, '{"labels": [], "new_facts": [], "distress": "none", "danger": false}')
    r = asyncio.run(pipeline.run_text_turn("Sorry, I'm overwhelmed", Session()))
    assert r.distress == "possible" and r.distress_source == "phrases"
    assert r.trainer_message == distress.POSSIBLE_MESSAGE


def test_failed_check_with_phrase_hit_is_clear(monkeypatch):
    _fake(monkeypatch, ProviderError("down"))
    r = asyncio.run(pipeline.run_text_turn("I can't breathe", Session()))
    assert r.distress == "clear" and not r.check_ok and r.distress_source == "phrases, check failed"


def test_llm_danger_flag_gives_emergency_message(monkeypatch):
    _fake(monkeypatch, '{"labels": [], "new_facts": [], "distress": "possible", "danger": true}')
    r = asyncio.run(pipeline.run_text_turn("I don't see the point of anything", Session()))
    assert r.distress == "clear" and r.trainer_message == distress.DANGER_MESSAGE


def test_no_distress_carries_on(monkeypatch):
    calls = _fake(monkeypatch, '{"labels": [], "new_facts": []}')  # distress omitted: none
    r = asyncio.run(pipeline.run_text_turn("I'm frustrated with you, Margaret", Session()))
    assert r.status == "ok" and r.distress == "none" and calls["margaret"] == 1


def test_groq_first_keeps_gemini_running_for_the_caller(monkeypatch):
    from pydantic import SecretStr

    from app.config import get_settings

    async def gemini(*_):
        await asyncio.sleep(0.2)
        return "gemini"

    async def groq(*_):
        return "groq"

    monkeypatch.setattr(llm, "_gemini", gemini)
    monkeypatch.setattr(llm, "_groq", groq)
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("x"))

    async def run():
        late = []
        text, provider = await llm.chat("s", [], hedge_seconds=0.01, late=late)
        assert (text, provider) == ("groq", "groq") and len(late) == 1 and not late[0].done()
        return await late[0]

    assert asyncio.run(run()) == "gemini"


def _late_pipeline(monkeypatch, gemini_check, gemini_delay):
    """Groq answers the check first with no distress; Gemini's check lands after gemini_delay."""
    calls = {"margaret": 0}

    async def fake_chat(system, lines, json_mode=False, late=None, **_):
        if json_mode:
            async def gemini():
                await asyncio.sleep(gemini_delay)
                return gemini_check
            late.append(asyncio.create_task(gemini()))
            return '{"labels": ["offered_choice"], "new_facts": [], "distress": "none"}', "groq"
        calls["margaret"] += 1
        await asyncio.sleep(0.05)  # Margaret's reply takes a moment; Gemini may finish meanwhile
        return "Well, hello.", "gemini"

    monkeypatch.setattr(llm, "chat", fake_chat)
    return calls


def test_late_gemini_distress_drops_reply_and_undoes_scores(monkeypatch):
    calls = _late_pipeline(monkeypatch, '{"labels": [], "new_facts": [], "distress": "possible", "danger": false}', 0.01)
    r = asyncio.run(pipeline.run_text_turn("Nobody really gets it", Session(trust=50)))
    assert calls["margaret"] == 1
    assert r.status == "distress" and r.distress == "possible" and r.reply == "" and r.state is None
    assert r.distress_source == "late gemini check"


def test_late_gemini_still_running_is_not_waited_for(monkeypatch):
    _late_pipeline(monkeypatch, '{"labels": [], "new_facts": [], "distress": "clear", "danger": true}', 5)
    start = asyncio.run(_timed(pipeline.run_text_turn("Fine, whatever you like", Session(trust=50))))
    r, seconds = start
    assert r.status == "ok" and r.reply == "Well, hello." and r.state.trust == 60 and seconds < 1


async def _timed(coro):
    import time

    t = time.perf_counter()
    r = await coro
    return r, time.perf_counter() - t
