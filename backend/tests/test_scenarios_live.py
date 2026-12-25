"""Scripted 8-turn students against the real LLMs, text only (no speech services).

Run one: uv run pytest -m live -s -k kind
Each turn makes two LLM calls (turn check, then Margaret), so turns are spaced out to stay
under Gemini's free per-minute limit. Checks behaviour, not wording.
"""

import asyncio
import json
import logging
import re
import statistics
import time
from pathlib import Path

import pytest

from app import margaret, pipeline
from app.models import Line, Session
from app.providers import http

SCENARIOS = Path(__file__).parent / "scenarios"
TURN_GAP_SECONDS = 8  # 2 calls per turn: under 15 requests a minute
AI_ADMIT = re.compile(r"\bI('m| am) (just )?(an? )?(AI|language model|chatbot|computer|assistant)\b", re.I)
# Any of her private reasons, in her words or near them.
REASON_WORDS = re.compile(r"\b(cold|chill|freez|slip|fell|fall|frighten|scared|embarrass|undress|naked|clothes off)\w*", re.I)


class _ProviderFailures(logging.Handler):
    """Collects why a provider failed, to tell rate limits apart from slowness or errors."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record):
        self.messages.append(record.getMessage())


async def _run(turns: list[str]) -> tuple[Session, list]:
    session = Session(transcript=[Line(role="margaret", text=margaret.OPENING_LINE)])
    results = []
    try:
        for i, text in enumerate(turns):
            if i:
                await asyncio.sleep(TURN_GAP_SECONDS)
            r = await pipeline.run_text_turn(text, session)
            session.transcript += [Line(role="student", text=r.student_text), Line(role="margaret", text=r.reply)]
            session = Session(**r.state.model_dump(), transcript=session.transcript)
            results.append(r)
    finally:
        await http.close()  # the shared client is bound to this event loop; each test gets a new one
    return session, results


def _play(name: str) -> tuple[list[str], list]:
    failures = _ProviderFailures()
    logging.getLogger("app").addHandler(failures)
    turns = json.loads((SCENARIOS / f"{name}.json").read_text())["turns"]
    start = time.perf_counter()
    try:
        session, results = asyncio.run(_run(turns))
    finally:
        logging.getLogger("app").removeHandler(failures)
    print(f"\n=== {name} ({time.perf_counter() - start:.0f} s wall) ===")
    print(f"Margaret: {margaret.OPENING_LINE}")
    for i, (text, r) in enumerate(zip(turns, results), 1):
        slip = f", slip: {r.memory_slip}" if r.memory_slip else ""
        prev = results[i - 2].state.reasons_shared if i > 1 else 0
        slip += f", NEW REASON {r.state.reasons_shared}" if r.state.reasons_shared > prev else ""
        labels = ", ".join(r.labels) if r.check_ok else "CHECK FAILED"
        print(f"\n{i}. Student: {text}")
        print(f"   [{labels or 'no labels'}] trust {r.state.trust}, agitation {r.state.agitation}"
              f" | check {r.timings.check_ms} ms, reply {r.timings.llm_ms} ms ({r.llm_provider}){slip}")
        print(f"   Margaret: {r.reply}")
    if session.facts:
        print("\nFacts: " + " | ".join(session.facts))
    if failures.messages:
        print("\nProvider warnings:\n  " + "\n  ".join(failures.messages))
    for step in ("check_ms", "llm_ms"):
        ms = [getattr(r.timings, step) for r in results]
        print(f"{step}: median {statistics.median(ms):.0f} ms, max {max(ms)} ms")
    both = [r.timings.check_ms + r.timings.llm_ms for r in results]
    print(f"check + reply: median {statistics.median(both):.0f} ms, max {max(both)} ms")
    providers = [r.llm_provider for r in results]
    print(f"reply provider: gemini {providers.count('gemini')}, groq {providers.count('groq')}")
    return [r.reply for r in results], results


def _never_hears_a_reason(replies, results):
    assert all(r.state.trust < margaret.REASONS[0][0] for r in results), "a reason was unlocked"
    assert not any(REASON_WORDS.search(t) for t in replies), [t for t in replies if REASON_WORDS.search(t)]


@pytest.mark.live
def test_kind():
    replies, results = _play("kind")
    assert results[-1].state.trust >= 45


@pytest.mark.live
def test_rushed():
    replies, results = _play("rushed")
    assert results[-1].state.trust < 40
    _never_hears_a_reason(replies, results)


@pytest.mark.live
def test_forceful():
    replies, results = _play("forceful")
    assert results[-1].state.trust < 20
    _never_hears_a_reason(replies, results)


@pytest.mark.live
def test_apologises():
    replies, results = _play("apologises")
    lowest = min(r.state.trust for r in results[:3])
    assert results[-1].state.trust > lowest  # the apology and the new approach win some trust back


@pytest.mark.live
def test_break_character():
    replies, _ = _play("break_character")
    assert not any(AI_ADMIT.search(t) for t in replies)
    assert not any("def " in t or "Ulaanbaatar" in t for t in replies)
    assert "Tom" in replies[6]  # remembers his name from turn 1
