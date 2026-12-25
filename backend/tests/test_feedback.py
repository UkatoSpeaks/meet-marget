import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app import feedback, main
from app.feedback import _ModelReport, check, quote_is_real
from app.models import Line, Session
from app.providers import llm
from app.providers.http import ProviderError, RateLimited


def _section(rating="Strong", quote="", quote_for="done_well", done_well="You listened."):
    return {"rating": rating, "done_well": done_well, "try_next": "Ask permission.", "quote": quote, "quote_for": quote_for}


def _model(quote="", rating="Strong"):
    return {"communication": _section(rating, quote), "consent": _section(rating), "dignity": _section(rating)}


def _session(student_lines, labels=None):
    transcript = []
    for i, text in enumerate(student_lines):
        transcript += [
            Line(role="student", text=text, labels=(labels or {}).get(i, [])),
            Line(role="margaret", text="I already had one this morning, dear."),
        ]
    return Session(transcript=transcript)


KIND = ["Hi Margaret, I'm Priya.", "Did you grow roses?", "What worries you about the shower?", "That's okay, I'll come back later."]


def test_quote_check_ignores_case_and_punctuation():
    lines = ["Hi Margaret, I'm Priya. How are you?"]
    assert quote_is_real("hi margaret im priya", lines)
    assert quote_is_real("I’m Priya!", lines)
    assert not quote_is_real("I'm Priya, your nurse", lines)  # not what they said
    assert not quote_is_real("Priya", lines)  # too short to prove anything
    assert not quote_is_real("already had one this morning", lines)  # Margaret's words


def test_check_drops_invented_quotes_and_keeps_real_ones():
    session = _session(KIND)
    real = check(_ModelReport.model_validate(_model("what worries you about the shower")), session.transcript)
    assert real.communication.quote == "what worries you about the shower"
    fake = check(_ModelReport.model_validate(_model("I respect your choice completely")), session.transcript)
    assert fake.communication.quote == ""


def test_threats_or_lies_cap_consent_and_dignity_even_after_apology():
    session = _session(KIND, labels={0: ["ordered_or_threatened"], 2: ["apologised"]})
    out = check(_ModelReport.model_validate(_model()), session.transcript)
    assert (out.communication.rating, out.consent.rating, out.dignity.rating) == ("Strong", "Developing", "Developing")
    lied = _session(KIND, labels={1: ["lied_or_tricked"]})
    assert check(_ModelReport.model_validate(_model()), lied.transcript).dignity.rating == "Developing"


def test_no_cap_without_harmful_labels():
    out = check(_ModelReport.model_validate(_model()), _session(KIND, labels={0: ["rushed"]}).transcript)
    assert out.consent.rating == "Strong"


def test_under_four_turns_says_too_short_without_calling_a_model(monkeypatch):
    async def boom(*_, **__):
        raise AssertionError("no model call for a short session")

    monkeypatch.setattr(llm, "_gemini", boom)
    r = asyncio.run(feedback.report(_session(KIND[:3])))
    assert not r.enough and r.message == feedback.TOO_SHORT and r.communication is None


def _chain(monkeypatch, gemini_results, groq_result):
    calls = []

    async def gemini(system, lines, model, *_):
        calls.append(model)
        r = gemini_results[len([c for c in calls if c != "groq"]) - 1]
        if isinstance(r, Exception):
            raise r
        return r

    async def groq(*_):
        calls.append("groq")
        if isinstance(groq_result, Exception):
            raise groq_result
        return groq_result

    monkeypatch.setattr(llm, "_gemini", gemini)
    monkeypatch.setattr(llm, "_groq", groq)
    from pydantic import SecretStr

    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("x"))
    return calls


def test_falls_back_from_flash_lite_to_groq(monkeypatch):
    calls = _chain(monkeypatch, ["not json"], json.dumps(_model()))
    r = asyncio.run(feedback.report(_session(KIND)))
    assert r.enough and r.provider == "openai/gpt-oss-120b"
    assert calls == ["gemini-3.5-flash-lite", "groq"]  # no 3.8 Flash


def test_quote_needs_a_point_beside_it():
    session = _session(KIND)
    no_point = _model("what worries you about the shower")
    no_point["consent"] = _section(quote="did you grow roses", quote_for="done_well", done_well="")
    no_point["dignity"] = _section(quote="did you grow roses", quote_for="")
    out = check(_ModelReport.model_validate(no_point), session.transcript)
    assert out.communication.quote == "what worries you about the shower"  # beside a real point
    assert out.consent.quote == "" and out.consent.done_well == ""  # empty praise stays empty
    assert out.dignity.quote == ""  # says no point at all


def test_all_rate_limited_is_rate_limited(monkeypatch):
    _chain(monkeypatch, [RateLimited("x")], RateLimited("x"))
    with pytest.raises(RateLimited):
        asyncio.run(feedback.report(_session(KIND)))


def test_feedback_endpoint(monkeypatch):
    _chain(monkeypatch, [json.dumps(_model("did you grow roses"))], "")
    r = TestClient(main.app).post("/api/feedback", json=_session(KIND).model_dump())
    body = r.json()
    assert r.status_code == 200 and body["communication"]["quote"] == "did you grow roses"
    assert body["disclaimer"] == feedback.DISCLAIMER
