"""Save one Margaret line in each candidate voice so they can be compared by ear.

Run from backend/: uv run python -m scripts.voice_samples
Output goes to backend/samples/ (git-ignored). Makes one TTS call per voice.
"""

import asyncio
from pathlib import Path

from app.providers import deepgram

LINE = "Oh, I've already had my shower this morning, thank you, love. Now, have you seen my crossword?"
VOICES = ["aura-2-theia-en", "flux-tegan-en", "flux-sharon-en"]
OUT = Path(__file__).resolve().parent.parent / "samples"


async def main() -> None:
    OUT.mkdir(exist_ok=True)
    for voice in VOICES:
        path = OUT / f"{voice}.mp3"
        path.write_bytes(await deepgram.speak(LINE, voice))
        print(f"saved {path.name} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    asyncio.run(main())
