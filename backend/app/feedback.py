"""The end-of-session report: communication, consent and dignity.

The feedback model writes it; code checks it. Quotes must be the student's own words, conduct
limits cap ratings, and very short sessions get no report at all.
"""

import json
import logging
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.config import get_settings
from app.models import Line, Session
from app.providers import llm
from app.providers.http import ProviderError, RateLimited

log = logging.getLogger(__name__)

PROMPT = (Path(__file__).parent / "prompts" / "feedback.md").read_text()

MIN_TURNS = 4
TOO_SHORT = "There isn't enough conversation to judge yet. Next time, try at least four turns with Margaret."
DISCLAIMER = "This is practice feedback from an AI, not a formal assessment."
# Conduct that a later apology can't erase: consent and dignity can't be Strong after it.
NOT_STRONG_AFTER = {"ordered_or_threatened", "lied_or_tricked"}
MIN_QUOTE_WORDS = 2  # a lone "okay" is in almost every transcript and proves nothing

Rating = Literal["Strong", "Developing", "Needs work", "Not enough to judge"]


class Section(BaseModel):
    rating: Rating
    done_well: str = Field("", max_length=400)  # may be empty: never invented praise
    try_next: str = Field("", max_length=400)
    quote: str = Field("", max_length=300)
    quote_for: Literal["done_well", "try_next", ""] = ""  # which point the quote supports


class Report(BaseModel):
    enough: bool = True
    message: str = ""  # shown instead of sections when the session was too short
    communication: Section | None = None
    consent: Section | None = None
    dignity: Section | None = None
    disclaimer: str = DISCLAIMER
    provider: str = ""  # debug only
    cost: dict[str, float] = {}  # estimated USD by service; debug only


class _ModelReport(BaseModel):
    communication: Section
    consent: Section
    dignity: Section

    @field_validator("communication", "consent", "dignity", mode="before")
    @classmethod
    def strip_text(cls, v: dict) -> dict:
        return {k: s.strip() if isinstance(s, str) else s for k, s in v.items()} if isinstance(v, dict) else v


def _norm(text: str) -> str:
    """Lower case, no punctuation, single spaces: 'I'm Priya!' and 'im priya' compare equal."""
    return " ".join(re.sub(r"[^\w\s]", "", text.lower().replace("’", "'")).split())


def quote_is_real(quote: str, student_lines: list[str]) -> bool:
    q = _norm(quote)
    if len(q.split()) < MIN_QUOTE_WORDS:
        return False
    return any(f" {q} " in f" {_norm(line)} " for line in student_lines)


def check(report: _ModelReport, transcript: list[Line]) -> _ModelReport:
    """Drop invented quotes and apply conduct limits. Returns a new report."""
    student = [l for l in transcript if l.role == "student"]
    texts = [l.text for l in student]
    harmful = any(NOT_STRONG_AFTER & set(l.labels) for l in student)
    out = report.model_copy(deep=True)
    for name in ("communication", "consent", "dignity"):
        section: Section = getattr(out, name)
        if section.quote and not quote_is_real(section.quote, texts):
            log.info("dropped a feedback quote not found in the transcript")
            section.quote = ""
        # A quote must sit beside a point it supports; without one it would read as evidence for nothing.
        if not section.quote or not section.quote_for or not getattr(section, section.quote_for):
            section.quote, section.quote_for = "", ""
        if harmful and name in ("consent", "dignity") and section.rating == "Strong":
            section.rating = "Developing"
    return out


def _request(transcript: list[Line]) -> list[Line]:
    rows = []
    for l in transcript:
        if l.role == "student":
            rows.append(f"Student [{', '.join(l.labels) or 'no labels'}]: {l.text}")
        else:
            rows.append(f"Margaret: {l.text}")
    # Built here, not from the browser, so the per-line length limit doesn't apply.
    return [Line.model_construct(role="student", text="Transcript:\n" + "\n".join(rows), labels=[])]


async def _ask(request: list[Line]) -> tuple[_ModelReport, str]:
    """Feedback model (Flash-Lite), then Groq. A bad answer counts as a failure, like an error."""
    s = get_settings()
    attempts = [(s.feedback_model, lambda: llm._gemini(PROMPT, request, s.feedback_model, True, 1500))]
    if s.groq_api_key:
        # Reasoning tokens count against Groq's limit, so it needs more room than Gemini.
        attempts.append((s.fallback_model, lambda: llm._groq(PROMPT, request, True, None, 3000)))
    limited = True
    for name, call in attempts:
        try:
            return _ModelReport.model_validate(json.loads(await call())), name
        except RateLimited:
            log.warning("feedback via %s rate limited", name)
        except (ProviderError, ValueError, ValidationError) as e:  # json errors are ValueErrors
            limited = False
            log.warning("feedback via %s failed: %s", name, type(e).__name__)
    if limited:
        raise RateLimited("feedback: every model rate limited")
    raise ProviderError("feedback: every model failed")


async def report(session: Session) -> Report:
    turns = sum(l.role == "student" for l in session.transcript)
    if turns < MIN_TURNS:
        return Report(enough=False, message=TOO_SHORT)
    result, provider = await _ask(_request(session.transcript))
    checked = check(result, session.transcript)
    return Report(
        communication=checked.communication, consent=checked.consent, dignity=checked.dignity, provider=provider
    )
