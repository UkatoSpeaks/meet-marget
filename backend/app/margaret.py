from pathlib import Path

from app.models import Line
from app.providers import llm

PROMPT = (Path(__file__).parent / "prompts" / "margaret.md").read_text()


async def reply(transcript: list[Line]) -> tuple[str, str]:
    """Margaret's next line given the whole conversation. Returns (text, provider)."""
    return await llm.chat(PROMPT, transcript)
