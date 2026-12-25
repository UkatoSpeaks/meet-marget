"""Trust and agitation. Code decides Margaret's mood; the LLM only labels the turn.

Every number here is a first draft, kept in one place so it is easy to tune.
"""

from typing import Literal, get_args

Label = Literal[
    "introduced_self",
    "acknowledged_feeling",
    "asked_open_question",
    "offered_choice",
    "explained_clearly",
    "asked_consent",
    "accepted_refusal",
    "apologised",
    "showed_interest",
    "rushed",
    "dismissed_feeling",
    "patronising",
    "ordered_or_threatened",
    "lied_or_tricked",
]
LABELS: tuple[str, ...] = get_args(Label)

START_TRUST = 40
START_AGITATION = 20

# label: (trust change, agitation change)
EFFECTS: dict[str, tuple[int, int]] = {
    "introduced_self": (8, -5),
    "acknowledged_feeling": (10, -10),
    "asked_open_question": (5, -3),
    "offered_choice": (12, -8),
    "explained_clearly": (5, -3),
    "asked_consent": (8, -5),
    "accepted_refusal": (12, -15),
    "apologised": (10, -12),
    "showed_interest": (5, -3),  # e.g. asking about her roses
    "rushed": (-10, 12),
    "dismissed_feeling": (-12, 12),
    "patronising": (-8, 8),
    "ordered_or_threatened": (-20, 25),
    "lied_or_tricked": (-20, 15),
}
ONCE_EVER = {"introduced_self"}
HALF_FROM_USE = 3  # a positive label's third use onwards gives half, so repeating a phrase doesn't win
HALF_FROM_USE_FOR = {"apologised": 2}  # one apology lands; a second is worth less
# Per-turn caps. Trust moves slowly (up 10, down 15) so one line can't make or break her; agitation can spike.
TRUST_UP, TRUST_DOWN = 10, 15
AGITATION_CAP = 25

FAST_WPM = 190
FAST_MIN_WORDS = 8  # a quick "yes, okay" is not rushing
FAST_PENALTY = (-4, 4)


# "I'm putting you down as refused. Your daughter won't be pleased" is not accepting a refusal.
# (Guilt-tripping is labelled ordered_or_threatened.)
CANCELS_ACCEPTED_REFUSAL = {"ordered_or_threatened", "dismissed_feeling"}


def clean_labels(labels: list[str]) -> list[str]:
    """Known labels only, each once, and no accepted_refusal alongside pressure in the same turn."""
    out = [l for l in dict.fromkeys(labels) if l in LABELS]
    if CANCELS_ACCEPTED_REFUSAL & set(out):
        out = [l for l in out if l != "accepted_refusal"]
    return out


def _clamp(v: int) -> int:
    return max(0, min(100, v))




def speaking_fast(wpm: float | None, words: int) -> bool:
    return wpm is not None and words >= FAST_MIN_WORDS and wpm > FAST_WPM


def apply(
    trust: int,
    agitation: int,
    counts: dict[str, int],
    labels: list[str],
    wpm: float | None = None,
    words: int = 0,
) -> tuple[int, int, dict[str, int]]:
    """Returns (trust, agitation, counts) after one turn. Inputs are not changed.

    counts is how many earlier turns used each label. Unknown labels are ignored.
    """
    new_counts = dict(counts)
    dt = da = 0
    for label in dict.fromkeys(labels):  # each label counts once per turn, order kept
        if label not in EFFECTS:
            continue
        used = counts.get(label, 0)
        if label in ONCE_EVER and used:
            continue
        t, a = EFFECTS[label]
        if t > 0 and used + 1 >= HALF_FROM_USE_FOR.get(label, HALF_FROM_USE):
            t, a = int(t / 2), int(a / 2)  # int() rounds toward zero for both signs
        dt, da = dt + t, da + a
        new_counts[label] = used + 1
    if "rushed" not in labels and speaking_fast(wpm, words):
        dt, da = dt + FAST_PENALTY[0], da + FAST_PENALTY[1]
    dt = max(-TRUST_DOWN, min(TRUST_UP, dt))
    da = max(-AGITATION_CAP, min(AGITATION_CAP, da))
    return _clamp(trust + dt), _clamp(agitation + da), new_counts


def words_per_minute(words: list[dict]) -> float | None:
    """From Deepgram word timings. Pauses inside the turn count, so a thoughtful speaker isn't 'fast'."""
    if len(words) < 2:
        return None
    seconds = words[-1]["end"] - words[0]["start"]
    return len(words) / seconds * 60 if seconds > 0 else None
