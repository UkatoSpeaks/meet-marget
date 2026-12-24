import re
from pathlib import Path

from app.models import Line
from app.providers import llm

PROMPT = (Path(__file__).parent / "prompts" / "margaret.md").read_text()

MAX_SENTENCES = 2
# A sentence ends at . ! or ? followed by a capital, even with no space ("tea.Sure"), which
# catches models that run two replies together.
# shortcut: splits after "Mrs." or "Dr." too; switch to a real sentence splitter if she starts using titles.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s*(?=[A-Z\"'‘“])")


def trim(text: str) -> str:
    """Keep her first two sentences. The prompt asks for this, but not every model obeys."""
    parts = [p.strip() for p in _SENTENCE_END.split(text.strip()) if p.strip()]
    return " ".join(parts[:MAX_SENTENCES])


async def reply(transcript: list[Line]) -> tuple[str, str]:
    """Margaret's next line given the whole conversation. Returns (text, provider)."""
    text, provider = await llm.chat(PROMPT, transcript)
    return trim(text), provider
