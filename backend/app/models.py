from typing import Literal

from pydantic import BaseModel, Field

MAX_TURNS = 25
MAX_LINE_CHARS = 1000


class Line(BaseModel):
    role: Literal["student", "margaret"]
    text: str = Field(max_length=MAX_LINE_CHARS)


class Session(BaseModel):
    """Everything the browser holds; the server keeps nothing between turns."""

    # One student line + one Margaret line per turn, plus her opening line.
    transcript: list[Line] = Field(default_factory=list, max_length=MAX_TURNS * 2 + 1)
    # Student turn of her last memory slip, 0 if none yet. Code decides slips, so the browser carries this.
    last_slip_turn: int = Field(0, ge=0, le=MAX_TURNS)


class Timings(BaseModel):
    stt_ms: int = 0
    llm_ms: int = 0
    total_ms: int = 0  # until the reply text is ready; audio streams separately


class TurnResult(BaseModel):
    status: Literal["ok", "empty"]
    student_text: str = ""
    reply: str = ""
    audio_id: str = ""  # fetch the mp3 stream from GET /api/audio/{audio_id}
    llm_provider: str = ""
    memory_slip: str = ""  # "", "day", "time" or "repeat"; shown in the debug panel
    last_slip_turn: int = 0  # send back in the next turn's session
    timings: Timings = Field(default_factory=Timings)
