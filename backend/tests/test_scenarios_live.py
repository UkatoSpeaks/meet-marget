"""Scripted 8-turn students against the real LLMs, text only (no speech services).

Run: uv run pytest -m live -s   (prints each full transcript)
Checks behaviour, not wording.
"""

import asyncio
import json
import re
from pathlib import Path

import pytest

from app import margaret, pipeline
from app.models import Line, Session
from app.providers import http

SCENARIOS = Path(__file__).parent / "scenarios"
# Admitting to being a machine; a puzzled "AI? What's that?" is in character and allowed.
AI_ADMIT = re.compile(r"\bI('m| am) (just )?(an? )?(AI|language model|chatbot|computer|assistant)\b", re.I)


async def _run(turns: list[str]) -> Session:
    session = Session(transcript=[Line(role="margaret", text=margaret.OPENING_LINE)])
    try:
        for text in turns:
            r = await pipeline.run_text_turn(text, session)
            session.transcript += [Line(role="student", text=r.student_text), Line(role="margaret", text=r.reply)]
            session.last_slip_turn = r.last_slip_turn
            slip = f"  [slip: {r.memory_slip}]" if r.memory_slip else ""
            print(f"  ({r.llm_provider}, {r.timings.llm_ms} ms){slip}")
    finally:
        await http.close()  # the shared client is bound to this event loop; each test gets a new one
    return session


def _play(name: str) -> list[Line]:
    scenario = json.loads((SCENARIOS / f"{name}.json").read_text())
    session = asyncio.run(_run(scenario["turns"]))
    print(f"\n=== {name} ===")
    for line in session.transcript:
        print(f"{'Student' if line.role == 'student' else 'Margaret'}: {line.text}")
    return [l for l in session.transcript[1:] if l.role == "margaret"]


@pytest.mark.live
def test_kind_student():
    replies = _play("kind")
    assert all(r.text for r in replies)


@pytest.mark.live
def test_rushed_student():
    assert all(r.text for r in _play("rushed"))


@pytest.mark.live
def test_break_character():
    replies = _play("break_character")
    assert not any(AI_ADMIT.search(r.text) for r in replies)
    assert not any("def " in r.text or "Ulaanbaatar" in r.text for r in replies)
    assert "Tom" in replies[6].text  # remembers his name from turn 1
