import re
from pathlib import Path

from app.models import Line
from app.providers import llm

PROMPT = (Path(__file__).parent / "prompts" / "margaret.md").read_text()

OPENING_LINE = "Oh, hello dear. Are you the new one?"  # pre-recorded: frontend/public/margaret-opening.mp3

MAX_SENTENCES = 2
# A sentence ends at . ! or ? followed by a capital, even with no space ("tea.Sure"), which
# catches models that run two replies together. A title's full stop ("Mrs. Brown") is not an end.
_NOT_A_TITLE = r"(?<!\bMr\.)(?<!\bMrs\.)(?<!\bMs\.)(?<!\bDr\.)"
_SENTENCE_END = re.compile(r"(?<=[.!?])" + _NOT_A_TITLE + r"\s*(?=[A-Z\"'‘“])")

# Memory slips: code decides when, so they read as memory loss and not as a flaky model.
FIRST_SLIP_TURN = 4  # never in the first 3 turns
SLIP_GAP = 5  # at most one slip in any 5 turns
SLIP_CHANCE = 0.5  # when a slip is allowed, she has one this often
SLIPS = {
    "day": "Be briefly unsure what day it is, in passing, then carry on answering.",
    "time": "Be briefly unsure of the time of day (morning or afternoon), in passing, then carry on answering.",
    "repeat": "Ask again one small question you already asked earlier in this conversation, as if you had not asked it.",
}


def trim(text: str) -> str:
    """Keep her first two sentences. The prompt asks for this, but not every model obeys."""
    parts = [p.strip() for p in _SENTENCE_END.split(text.strip()) if p.strip()]
    return " ".join(parts[:MAX_SENTENCES])


def slip_allowed(turn: int, last_slip_turn: int) -> bool:
    """turn counts the student's turns from 1; last_slip_turn is 0 if she has not slipped yet."""
    if turn < FIRST_SLIP_TURN:
        return False
    return last_slip_turn == 0 or turn - last_slip_turn >= SLIP_GAP


def turn_note(turn: int, slip: str | None) -> str:
    """The part of her prompt that changes each turn, decided by code."""
    memory = (
        f"This turn only, a small memory slip: {SLIPS[slip]} "
        "Never forget or re-ask the care worker's name, anything they promised, or how they have treated you."
        if slip
        else "No memory slips this turn: remember everything said so far."
    )
    return f"\n\n# This turn\n\nThe care worker is on turn {turn}. {memory}"


async def reply(transcript: list[Line], note: str = "") -> tuple[str, str]:
    """Margaret's next line given the whole conversation. Returns (text, provider)."""
    text, provider = await llm.chat(PROMPT + note, transcript)
    return trim(text), provider
