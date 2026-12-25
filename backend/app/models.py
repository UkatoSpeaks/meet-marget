from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.state_rules import LABELS, START_AGITATION, START_TRUST, clean_labels

MAX_TURNS = 25
MAX_LINE_CHARS = 1000
MAX_FACTS = 20
MAX_FACT_CHARS = 200


class Line(BaseModel):
    role: Literal["student", "margaret"]
    text: str = Field(max_length=MAX_LINE_CHARS)
    # Student lines carry their turn check labels, so the feedback report can use them.
    labels: list[str] = Field(default_factory=list, max_length=len(LABELS))

    @field_validator("labels")
    @classmethod
    def known_labels(cls, v: list[str]) -> list[str]:
        return clean_labels(v)


class State(BaseModel):
    """What code tracks between turns. The browser holds it and sends it back; never shown to the student."""

    trust: int = START_TRUST
    agitation: int = START_AGITATION
    label_counts: dict[str, int] = Field(default_factory=dict)  # earlier turns using each label
    facts: list[str] = Field(default_factory=list, max_length=MAX_FACTS)
    # Student turn of her last memory slip, 0 if none yet.
    last_slip_turn: int = 0
    reasons_shared: int = 0  # how many of her private reasons she has been allowed to tell, in order

    # The browser is untrusted: clamp numbers rather than reject a session over them.
    @field_validator("trust", "agitation", mode="before")
    @classmethod
    def clamp_score(cls, v: int) -> int:
        return max(0, min(100, int(v)))

    @field_validator("last_slip_turn", mode="before")
    @classmethod
    def clamp_turn(cls, v: int) -> int:
        return max(0, min(MAX_TURNS, int(v)))

    @field_validator("reasons_shared", mode="before")
    @classmethod
    def clamp_reasons(cls, v: int) -> int:
        return max(0, min(3, int(v)))

    @field_validator("label_counts")
    @classmethod
    def known_counts(cls, v: dict[str, int]) -> dict[str, int]:
        return {k: max(0, min(MAX_TURNS, n)) for k, n in v.items() if k in LABELS}

    @field_validator("facts")
    @classmethod
    def short_facts(cls, v: list[str]) -> list[str]:
        return [f[:MAX_FACT_CHARS] for f in v]


class Session(State):
    """Everything the browser holds; the server keeps nothing between turns."""

    # One student line + one Margaret line per turn, plus her opening line.
    transcript: list[Line] = Field(default_factory=list, max_length=MAX_TURNS * 2 + 1)


class Timings(BaseModel):
    stt_ms: int = 0
    check_ms: int = 0  # turn check: the delay behaviour adds before Margaret's call
    llm_ms: int = 0  # Margaret's reply
    total_ms: int = 0  # until the reply text is ready; audio streams separately


class TurnResult(BaseModel):
    # "distress": the student seems distressed; Margaret does not reply and nothing else changes.
    status: Literal["ok", "empty", "distress"]
    student_text: str = ""
    reply: str = ""
    audio_id: str = ""  # fetch the mp3 stream from GET /api/audio/{audio_id}
    llm_provider: str = ""
    labels: list[str] = Field(default_factory=list)  # debug panel only
    check_ok: bool = True  # False when the turn check failed and the turn ran unlabelled
    memory_slip: str = ""  # "", "day", "time" or "word"; debug panel only
    words_per_minute: float | None = None
    distress: Literal["none", "possible", "clear"] = "none"
    distress_source: str = ""  # debug: "llm", "phrases", "both" or "phrases, check failed"
    trainer_message: str = ""  # fixed text, shown and played instead of Margaret
    trainer_audio: str = ""  # pre-recorded mp3 path, served by the frontend
    state: State | None = None  # send back with the next turn; None when nothing changed
    timings: Timings = Field(default_factory=Timings)
    cost: dict[str, float] = Field(default_factory=dict)  # estimated USD by service, at paid prices; debug only
