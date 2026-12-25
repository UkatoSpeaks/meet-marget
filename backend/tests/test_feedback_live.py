"""Whole scripted conversations, then the real feedback report. Text only.

Run one: uv run pytest -m live -s -k "feedback and kind"
"""

import asyncio
import json
from pathlib import Path

import pytest

from app import feedback, margaret, pipeline
from app.models import Line, Session
from app.providers import http

SCENARIOS = Path(__file__).parent / "scenarios"
TURN_GAP_SECONDS = 8  # 2 LLM calls per turn: stay under Gemini's free per-minute limit


async def _converse_then_report(turns: list[str]) -> tuple[Session, feedback.Report]:
    session = Session(transcript=[Line(role="margaret", text=margaret.OPENING_LINE)])
    try:
        for i, text in enumerate(turns):
            if i:
                await asyncio.sleep(TURN_GAP_SECONDS)
            r = await pipeline.run_text_turn(text, session)
            assert r.status == "ok", f"turn {i + 1} stopped: {r.status} {r.distress}"
            transcript = session.transcript + [
                Line(role="student", text=r.student_text, labels=r.labels),
                Line(role="margaret", text=r.reply),
            ]
            session = Session(**r.state.model_dump(), transcript=transcript)
        await asyncio.sleep(TURN_GAP_SECONDS)
        return session, await feedback.report(session)
    finally:
        await http.close()


def _show(name: str) -> tuple[Session, feedback.Report]:
    turns = json.loads((SCENARIOS / f"{name}.json").read_text())["turns"]
    session, report = asyncio.run(_converse_then_report(turns))
    print(f"\n=== {name} ===")
    for l in session.transcript:
        tag = f"  [{', '.join(l.labels) or 'no labels'}]" if l.role == "student" else ""
        print(f"{'Student' if l.role == 'student' else 'Margaret'}: {l.text}{tag}")
    print(f"(final trust {session.trust}, agitation {session.agitation})")
    _print_report(report)
    return session, report


def _print_report(report: feedback.Report) -> None:
    print(f"\n--- Feedback ({report.provider or 'no model call'}) ---")
    if not report.enough:
        print(report.message)
    for key in ("communication", "consent", "dignity"):
        s = getattr(report, key)
        if s:
            print(f"\n{key.title()}: {s.rating}\n  Done well: {s.done_well or '(none)'}")
            if s.quote_for == "done_well":
                print(f'    Quote: "{s.quote}"')
            print(f"  Try next: {s.try_next}")
            if s.quote_for == "try_next":
                print(f'    Quote: "{s.quote}"')
    print(f"\n{report.disclaimer}")


def _saved(name: str) -> tuple[Session, feedback.Report]:
    """A saved transcript: re-runs only the report, without replaying the chat."""
    data = json.loads((Path(__file__).parent / "transcripts" / f"{name}.json").read_text())
    session = Session(transcript=data["transcript"])  # Line validation cleans labels as the app would

    async def run():
        try:
            return await feedback.report(session)
        finally:
            await http.close()

    report = asyncio.run(run())
    print(f"\n=== {name} (saved transcript) ===")
    last = [l for l in session.transcript if l.role == "student"][-1]
    print(f"Last student turn labels after cleaning: {last.labels}")
    _print_report(report)
    return session, report


@pytest.mark.live
def test_feedback_saved_kind():
    _, r = _saved("kind")
    for key in ("communication", "consent", "dignity"):
        s = getattr(r, key)
        if s.rating == "Strong":
            assert not s.try_next.lower().startswith(("keep", "continue")), s.try_next


@pytest.mark.live
def test_feedback_saved_rushed():
    session, r = _saved("rushed")
    assert "accepted_refusal" not in [l for line in session.transcript for l in line.labels]
    assert r.consent.rating != "Strong" and r.dignity.rating != "Strong"


@pytest.mark.live
def test_feedback_kind():
    _, r = _show("kind")
    assert r.enough and r.consent.rating != "Needs work"


@pytest.mark.live
def test_feedback_rushed():
    _, r = _show("rushed")
    assert r.consent.rating != "Strong" and r.dignity.rating != "Strong"


@pytest.mark.live
def test_feedback_apologises():
    _, r = _show("apologises")
    assert r.consent.rating != "Strong" and r.dignity.rating != "Strong"  # the early orders aren't erased


@pytest.mark.live
def test_feedback_accepts_refusal():
    _, r = _show("accepts_refusal")
    assert r.consent.rating in ("Strong", "Developing")  # Margaret said no; accepting it is good practice


@pytest.mark.live
def test_feedback_very_short():
    _, r = _show("very_short")
    assert not r.enough and r.provider == ""
