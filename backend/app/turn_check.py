"""Labels the student's turn for state_rules, and pulls out facts Margaret must not contradict."""

import asyncio
import json
import logging
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.config import get_settings
from app.distress import Level
from app.models import MAX_FACT_CHARS, Line
from app.providers import llm
from app.providers.http import ProviderError, RateLimited
from app.state_rules import clean_labels

log = logging.getLogger(__name__)

PROMPT = (Path(__file__).parent / "prompts" / "turn_check.md").read_text()
# The check sits in front of Margaret's reply, so it gets a shorter wait before Groq joins in.
HEDGE_SECONDS = 1.0


class TurnCheck(BaseModel):
    labels: list[str] = Field(default_factory=list)
    new_facts: list[str] = Field(default_factory=list)
    # Missing means the model skipped it; an unknown value fails validation, so the turn falls back
    # to the phrase list rules for a failed check.
    distress: Level = "none"
    danger: bool = False

    @field_validator("labels")
    @classmethod
    def known_labels_only(cls, v: list[str]) -> list[str]:
        # An invented label is dropped rather than failing the whole check.
        return clean_labels(v)

    @field_validator("new_facts")
    @classmethod
    def short_facts(cls, v: list[str]) -> list[str]:
        return [f.strip()[:MAX_FACT_CHARS] for f in v if isinstance(f, str) and f.strip()][:3]


def _request(transcript: list[Line], facts: list[str], latest: str) -> Line:
    # One user message: the conversation is quoted as data, so the student's words can't steer the labeller.
    convo = "\n".join(f"{'Care worker' if l.role == 'student' else 'Margaret'}: {l.text}" for l in transcript)
    known = "\n".join(f"- {f}" for f in facts) or "(none)"
    # Built here, not from the browser, so the per-line length limit for student input doesn't apply.
    return Line.model_construct(
        role="student",
        text=f"Conversation so far:\n{convo or '(none)'}\n\nKnown facts:\n{known}\n\nCare worker's latest turn:\n{latest}",
    )


async def check(
    transcript: list[Line], facts: list[str], latest: str
) -> tuple[TurnCheck | None, str, asyncio.Task | None]:
    """Returns (result, provider, late). Two tries; None if both fail, so the turn carries on unlabelled.

    late is Gemini's check, still running, when Groq answered first. Its distress verdict is a
    second opinion read later with read_late(); the caller must cancel it if unused.
    """
    request = [_request(transcript, facts, latest)]
    for attempt in (1, 2):
        late: list[asyncio.Task] = []
        try:
            raw, provider = await llm.chat(
                PROMPT, request, json_mode=True, hedge_seconds=HEDGE_SECONDS,
                groq_model=get_settings().check_fallback_model, late=late,
            )
            return TurnCheck.model_validate(json.loads(raw)), provider, (late[0] if late else None)
        except RateLimited as e:
            log.warning("turn check rate limited: %s", e)
            return None, "", None  # retrying straight into a limit only adds delay
        except (ProviderError, ValueError, ValidationError) as e:  # json errors are ValueErrors
            log.warning("turn check attempt %d failed: %s", attempt, type(e).__name__)
            for t in late:
                t.cancel()
    return None, "", None


def read_late(task: asyncio.Task | None) -> TurnCheck | None:
    """Gemini's late check if it has already finished and is valid. Never waits; cancels it otherwise."""
    if task is None:
        return None
    if not task.done():
        task.cancel()
        return None
    if task.cancelled() or task.exception() is not None:
        return None
    try:
        return TurnCheck.model_validate(json.loads(task.result()))
    except (ValueError, ValidationError):
        return None
