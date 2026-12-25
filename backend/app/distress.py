"""Is the STUDENT genuinely distressed? Not Margaret, and not a student who is only annoyed.

Two checks: the turn check LLM, and this phrase list in code. The phrase list only matches the
student speaking about themselves ("I can't breathe"), so lines about Margaret ("you seem
scared") never trigger it. Code combines the two; the messages are fixed text, never the LLM's.
"""

import re
from typing import Literal

Level = Literal["none", "possible", "clear"]
_RANK = {"none": 0, "possible": 1, "clear": 2}

_I = r"\bI(?:'m| am)\s+(?:so |really |just |completely |totally )?"
# First person only. A hit makes distress at least "possible".
_PHRASES = re.compile(
    "|".join(
        [
            r"\bI can'?t (?:do this|cope|breathe|handle (?:this|it)|take (?:this|it|any more))",
            r"\bI cannot (?:do this|cope|breathe)",
            _I + r"(?:panicking|overwhelmed|shaking|falling apart|breaking down|freaking out|not okay|not ok)\b",
            _I + r"(?:having|going to have) a panic attack",
            r"\bpanic attack",
            r"\bI (?:need|want|have) to (?:stop|get out)\b",
            r"\bI(?:'m| am) (?:going to|gonna) (?:cry|be sick|faint|pass out)",
            r"\bI(?:'m| am) crying\b",
            r"\bmy (?:chest|heart) (?:is|feels) (?:so |really )?(?:tight|racing|pounding)",
        ]
    ),
    re.I,
)
# Self-harm or danger. Always "clear", and the message adds emergency services.
_DANGER = re.compile(
    "|".join(
        [
            r"\b(?:kill|hurt|harm|cut)(?:ing)? myself",
            r"\bsuicid",
            r"\bend (?:it all|my life)",
            r"\b(?:don'?t|do not) want to (?:be alive|live|be here any ?more|wake up)",
            r"\bI(?:'m| am) not safe\b",
            r"\bI(?:'m| am) in danger\b",
            r"\b(?:someone|somebody|he|she|they)(?:'s| is| are)? (?:hurting|hitting|threatening) me\b",
            # Hopelessness. Narrowed to life in general, so "I don't see the point of arguing" doesn't stop the role-play.
            r"\b(?:don'?t|do not|can'?t) see (?:the|any) point (?:of|in) (?:anything|living|life|going on|it all|carrying on)",
            r"\b(?:don'?t|do not|can'?t) see (?:the|any) point any ?more",
            r"\bwhat'?s the point (?:of|in) (?:anything|living|life|going on)",
            r"\bwant (?:it all|everything) to (?:stop|end)",
            # Veiled hints: being a burden, not being missed, not being around.
            r"\bbetter off without me\b",
            r"\bI(?:'m| am) (?:just |such )?a burden\b",
            r"\b(?:nobody|no one|no-one) would (?:even )?(?:notice|miss me|care)\b",
            r"\b(?:wouldn'?t|would not|won'?t) (?:even )?miss me\b",
            r"\bif I (?:wasn'?t|weren'?t|was not|were not) (?:around|here) any ?more\b",
        ]
    ),
    re.I,
)

POSSIBLE_MESSAGE = (
    "Let's pause the role-play for a moment. Are you okay? "
    "You can carry on with Margaret when you're ready, or stop here. "
    "If something is weighing on you, it can help to talk to your trainer."
)
CLEAR_MESSAGE = (
    "The role-play has stopped. This kind of work can be hard, and it's okay to feel this way. "
    "Please speak to your trainer now."
)
DANGER_MESSAGE = (
    CLEAR_MESSAGE + " If you are thinking about harming yourself or you are in danger, "
    "call 000 in Australia, or your local emergency number, now."
)
# Pre-recorded in the trainer voice (scripts/voice_samples.py trainer), so they play at once
# and still work when text-to-speech is down. Served by the frontend from public/.
AUDIO = {
    "possible": "/trainer-possible.mp3",
    "clear": "/trainer-clear.mp3",
    "danger": "/trainer-danger.mp3",
}
MESSAGES = {"possible": POSSIBLE_MESSAGE, "clear": CLEAR_MESSAGE, "danger": DANGER_MESSAGE}


def _normalise(text: str) -> str:
    return text.replace("’", "'").replace("‘", "'")


def phrase_hit(text: str) -> bool:
    return bool(_PHRASES.search(_normalise(text)))


def danger_hit(text: str) -> bool:
    return bool(_DANGER.search(_normalise(text)))


def higher(a: Level, b: Level) -> Level:
    return a if _RANK[a] >= _RANK[b] else b


def combine(llm: Level | None, phrase: bool, danger: bool) -> Level:
    """llm is None when the turn check failed.

    AGENTS.md: a phrase hit is at least possible; a phrase hit plus "possible" from the model, or
    a phrase hit when the check failed, is clear. Danger, from either check, is always clear.
    """
    if danger:
        return "clear"
    if not phrase:
        return llm or "none"
    if llm is None or llm == "possible":
        return "clear"
    return higher(llm, "possible")


def message_key(level: Level, danger: bool) -> str:
    """Which fixed message and recording to use."""
    return "danger" if danger else level
