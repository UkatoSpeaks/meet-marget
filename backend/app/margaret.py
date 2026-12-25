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
SLIP_MAX_AGITATION = 60  # an upset Margaret is sharp; a slip then would read as a joke
# Described, not scripted: an example line gets copied word for word.
SLIPS = {
    "day": "unsure what day of the week it is, or briefly mixing it up with another day, then correcting or shrugging it off",
    "time": "unsure of the time of day or whether a meal has happened yet, then shrugging it off",
    "word": "reaching for an ordinary everyday word and not finding it, so you describe the thing or call it 'the thingummy' instead",
}

# Her private reasons, unlocked by trust. A locked reason is left out of the prompt entirely,
# so the model cannot leak it to a student who hasn't earned it.
REASONS = [
    (55, "The bathroom is cold, and you hate being cold."),
    (65, "You slipped in that bathroom once and it frightened you badly."),
    (75, "You are embarrassed to be seen undressed by someone you hardly know."),
]
# A new reason comes out only when the student has just asked or acknowledged how she feels.
REASON_PROMPTS = {"asked_open_question", "acknowledged_feeling"}
REFUSE_AGITATION = 80  # above this she wants them gone, and shares nothing new

AGREE_TRUST = 80  # she may agree only above this, calm, and once asked for consent
AGREE_MAX_AGITATION = 40

# "I already had one this morning", in the ways she tends to say it. Counted from the transcript.
_ALREADY = re.compile(
    r"already (had|washed|showered|done)|had (one|my shower|a shower|a wash|a good wash) (this morning|earlier)", re.I
)
MAX_ALREADY = 2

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


def slip_allowed(turn: int, last_slip_turn: int, agitation: int = 0) -> bool:
    """turn counts the student's turns from 1; last_slip_turn is 0 if she has not slipped yet."""
    if turn < FIRST_SLIP_TURN or agitation > SLIP_MAX_AGITATION:
        return False
    return last_slip_turn == 0 or turn - last_slip_turn >= SLIP_GAP


def may_agree(state: State) -> bool:
    return (
        state.trust > AGREE_TRUST
        and state.agitation < AGREE_MAX_AGITATION
        and state.label_counts.get("asked_consent", 0) > 0
    )


def mood(state: State) -> str:
    """How she behaves now, from AGENTS.md's behaviour table."""
    t, a = state.trust, state.agitation
    if t < 20 or a > REFUSE_AGITATION:
        return "You have had enough of this care worker. Refuse firmly and ask them to leave your room."
    upset = " You are upset and short-tempered with them." if a >= 50 else ""
    if t < 45:
        return "You are guarded with this care worker. Give short answers and keep refusing." + upset
    if may_agree(state):
        return (
            "You trust this care worker and they have asked your permission. If they have made you feel safe, "
            "you may agree to a shower or a wash at the sink, or to try later. You may still say no."
        )
    no_wash = (
        " Do not accept or suggest any kind of wash, now or later: no shower, sink or basin wash, or sponge bath. "
        "Saying they can come back and ask you again is fine."
    )
    if t <= AGREE_TRUST or a >= AGREE_MAX_AGITATION:
        return "You are warming to this care worker. Chat more freely, but you still don't want a shower." + upset + no_wash
    return "You trust this care worker, but they have not asked your permission." + no_wash


def unlocked_reasons(state: State) -> int:
    if state.agitation > REFUSE_AGITATION:
        return 0
    return sum(state.trust >= need for need, _ in REASONS)


def offers_new_reason(state: State, labels: list[str]) -> bool:
    """At most one new reason a turn, only if earned by trust and invited by the student just now."""
    return state.reasons_shared < unlocked_reasons(state) and bool(REASON_PROMPTS & set(labels))


def reasons_note(shared: int, new: bool) -> str:
    """shared counts reasons offered so far, including this turn's new one if new."""
    told = [r for _, r in REASONS[: shared - new]]
    parts = []
    if told:
        parts.append("Reasons you have already told them (you may come back to these):\n" + "\n".join(f"- {r}" for r in told))
    if new:
        parts.append(
            "After answering what they said, you may now tell them one new reason, in your own words:\n"
            f"- {REASONS[shared - 1][1]}"
        )
    if not told and not new:
        return (
            "You are not ready to tell them why you don't want a shower. Do not give or hint at any reason."
        )
    parts.append("You have no other reasons to give, so do not invent or hint at any others.")
    return "\n".join(parts)


def already_said(transcript: list[Line]) -> int:
    """How often she has said she already had one this morning."""
    return sum(bool(_ALREADY.search(l.text)) for l in transcript if l.role == "margaret")


def refusal_note(times_said: int) -> str:
    if times_said >= MAX_ALREADY:
        return (
            "You have already said twice that you had one this morning. Do not say that again. "
            "If you refuse, do it a different way."
        )
    return "Vary how you say no. Don't reuse your earlier words."


def turn_note(
    turn: int, slip: str | None, state: State | None = None, new_reason: bool = False, times_said: int = 0
) -> str:
    """The part of her prompt that changes each turn, decided by code."""
    state = state or State()
    memory = (
        f"This turn you MUST show a small memory slip: {SLIPS[slip]}. First answer what they said, then let the slip "
        "come out naturally, in your own words. Never forget or re-ask the care worker's name, anything they promised, "
        "or how they have treated you."
        if slip
        else "No memory slips this turn: remember everything said so far."
    )
    facts = "\n".join(f"- {f}" for f in state.facts)
    known = f"\n\nThings you know for certain (never contradict these):\n{facts}" if facts else ""
    return (
        f"\n\n# This turn\n\nThe care worker is on turn {turn}.\n\nYour mood: {mood(state)}"
        f"\n\n{reasons_note(state.reasons_shared, new_reason)}{known}\n\n{refusal_note(times_said)}\n\n{memory}"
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
