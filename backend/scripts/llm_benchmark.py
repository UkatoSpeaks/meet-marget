"""Time Margaret's reply from Gemini and from Groq, called directly (no hedging), to see
whether the 2.5 s hedge in llm.chat is set sensibly. Each run uses real free-tier quota.

Run from backend/:
  uv run python -m scripts.llm_benchmark        # 3 calls to each provider
  uv run python -m scripts.llm_benchmark 5
"""

import asyncio
import statistics
import sys
import time

from app import margaret
from app.config import get_settings
from app.models import Line
from app.providers import http, llm

LINES = [
    Line(role="margaret", text=margaret.OPENING_LINE),
    Line(role="student", text="Hi Margaret, I'm Priya. I'm here to help you with your shower this morning."),
]


async def time_one(name: str, call) -> float | None:
    t = time.perf_counter()
    try:
        await call()
    except http.ProviderError as e:
        print(f"  {name}: failed ({e})")
        return None
    return (time.perf_counter() - t) * 1000


async def main() -> None:
    n = int(sys.argv[1]) if sys.argv[1:] else 3
    s = get_settings()
    system = margaret.PROMPT + margaret.turn_note(1, None)
    calls = {"gemini": lambda: llm._gemini(system, LINES, s.fast_model)}
    if s.groq_api_key:
        calls["groq"] = lambda: llm._groq(system, LINES)
    for name, call in calls.items():
        ms = [m for _ in range(n) if (m := await time_one(name, call)) is not None]
        if ms:
            print(f"{name}: median {statistics.median(ms):.0f} ms, min {min(ms):.0f}, max {max(ms):.0f} ({len(ms)}/{n} ok)")
    await http.close()


if __name__ == "__main__":
    asyncio.run(main())
