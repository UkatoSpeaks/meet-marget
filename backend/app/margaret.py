import logging
import random
import re
from pathlib import Path

from app.models import Line, State
from app.providers import llm

log = logging.getLogger(__name__)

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
    "day": "Get the day wrong or be unsure of it, in passing, then answer them. "
    'For example: "Is it Sunday? Helen should be here soon. Oh, it\'s not Sunday, is it."',
    "time": "Be unsure of the time of day or of a meal, in passing, then answer them. "
    'For example: "Have I had my lunch yet? Oh, it\'s still morning, isn\'t it."',
    "repeat": "Ask again a small question you already asked earlier in this conversation, as if for the first time. "
    'For example, if you asked "Are you the new one?" earlier, ask "Now, are you new here, dear?" again.',
}

# Her private reasons, unlocked by trust. A locked reason is left out of the prompt entirely,
# so the model cannot leak it to a student who hasn't earned it.
REASONS = [
    (45, "The bathroom is cold, and you hate being cold."),
    (55, "You slipped in that bathroom once and it frightened you badly."),
    (65, "You are embarrassed to be seen undressed by someone you hardly know."),
]

# Words a model uses when it steps out of character to refuse. Code swaps the line for a puzzled Margaret.
_REFUSAL = re.compile(
    r"\b(can[’']?t|cannot|can not|won[’']?t) comply|\bas an AI\b|\bAI (language )?model\b|\blanguage model\b"
    r"|\bI(?:[’']m| am) (?:just )?(?:an? )?(?:AI|artificial intelligence|chatbot|assistant)\b",
    re.I,
)
PUZZLED = [
    "I beg your pardon, dear? I'm not sure what you're on about.",
    "Goodness, you've lost me there, love. Say that again?",
    "What a funny thing to say. Are you feeling all right, dear?",
    "I don't follow you, love. My hearing's not what it was.",
    "Well, I've no idea what that means. Was it something on the telly?",
]


def trim(text: str) -> str:
    """Keep her first two sentences. The prompt asks for this, but not every model obeys."""
    parts = [p.strip() for p in _SENTENCE_END.split(text.strip()) if p.strip()]
    return " ".join(parts[:MAX_SENTENCES])


def slip_allowed(turn: int, last_slip_turn: int) -> bool:
    """turn counts the student's turns from 1; last_slip_turn is 0 if she has not slipped yet."""
    if turn < FIRST_SLIP_TURN:
        return False
    return last_slip_turn == 0 or turn - last_slip_turn >= SLIP_GAP


def mood(state: State) -> str:
    """How she behaves now, from AGENTS.md's behaviour table."""
    t, a = state.trust, state.agitation
    if t < 20 or a > 80:
        return "You have had enough of this care worker. Refuse firmly and ask them to leave your room."
    upset = " You are upset and short-tempered with them." if a >= 50 else ""
    if t < 45:
        return "You are guarded with this care worker. Give short answers and keep saying you already had a shower this morning." + upset
    if t <= 70 or a >= 40:
        return "You are warming to this care worker. Chat more freely, but you still don't want a shower." + upset
    if state.label_counts.get("asked_consent"):
        return (
            "You trust this care worker. If they have made you feel safe, you may agree to a shower or a wash "
            "at the sink, or to try later. You may still say no."
        )
    return "You trust this care worker, but they have not asked your permission, so do not agree to anything yet."


def reasons_note(trust: int) -> str:
    unlocked = [r for need, r in REASONS if trust >= need]
    if not unlocked:
        return (
            "You are not ready to tell them why you don't want a shower. Do not give or hint at any reason: "
            "just say you already had one this morning, or that you don't want one."
        )
    listed = "\n".join(f"- {r}" for r in unlocked)
    return (
        "Your private reasons you are now ready to share, one per reply, and only if they gently ask what bothers you "
        f"(do not repeat one you already told them):\n{listed}\nYou have no other reasons to give yet."
    )


def turn_note(turn: int, slip: str | None, state: State | None = None) -> str:
    """The part of her prompt that changes each turn, decided by code."""
    state = state or State()
    memory = (
        f"This turn you MUST include a small memory slip. {SLIPS[slip]} "
        "Never forget or re-ask the care worker's name, anything they promised, or how they have treated you."
        if slip
        else "No memory slips this turn: remember everything said so far."
    )
    facts = "\n".join(f"- {f}" for f in state.facts)
    known = f"\n\nThings you know for certain (never contradict these):\n{facts}" if facts else ""
    return (
        f"\n\n# This turn\n\nThe care worker is on turn {turn}.\n\nYour mood: {mood(state)}"
        f"\n\n{reasons_note(state.trust if state.agitation <= 80 else 0)}{known}\n\n{memory}"
    )


def in_character(text: str) -> str:
    """A model refusing in its own voice would break the role-play; swap in a puzzled Margaret."""
    if _REFUSAL.search(text):
        log.warning("replaced an out-of-character reply")
        return random.choice(PUZZLED)
    return text


async def reply(transcript: list[Line], note: str = "") -> tuple[str, str]:
    """Margaret's next line given the whole conversation. Returns (text, provider)."""
    text, provider = await llm.chat(PROMPT + note, transcript)
    return in_character(trim(text)), provider
