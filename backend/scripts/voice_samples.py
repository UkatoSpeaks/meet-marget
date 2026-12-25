"""Save Margaret lines as mp3 so voices can be compared by ear. Output goes to backend/samples/ (git-ignored).

Run from backend/:
  uv run python -m scripts.voice_samples              # one line in each Deepgram candidate voice
  uv run python -m scripts.voice_samples cartesia     # one line in CARTESIA_VOICE_ID at CARTESIA_SPEED
  uv run python -m scripts.voice_samples opening      # re-record her fixed opening line (Cartesia) into the frontend
  uv run python -m scripts.voice_samples trainer      # re-record the fixed distress messages (Deepgram TRAINER_VOICE)
"""

import asyncio
import sys
from pathlib import Path

from app.config import get_settings
from app import distress
from app.margaret import OPENING_LINE
from app.providers import cartesia, deepgram

DEEPGRAM_LINE = "Oh, I've already had my shower this morning, thank you, love. Now, have you seen my crossword?"
CARTESIA_LINE = "Oh, hello dear. A shower? No, no... I already had one this morning."
DEEPGRAM_VOICES = ["aura-2-theia-en", "flux-tegan-en", "flux-sharon-en"]
OUT = Path(__file__).resolve().parent.parent / "samples"
PUBLIC = Path(__file__).resolve().parents[2] / "frontend" / "public"
OPENING = PUBLIC / "margaret-opening.mp3"


def save(name: str, audio: bytes) -> None:
    path = OUT / f"{name}.mp3"
    path.write_bytes(audio)
    print(f"saved {path} ({len(audio) // 1024} KB)")


async def main() -> None:
    if sys.argv[1:] == ["opening"]:
        # Same voice settings as her live replies, so the opening and the rest sound alike.
        OPENING.write_bytes(b"".join([c async for c in cartesia.speak_stream(OPENING_LINE)]))
        print(f"saved {OPENING}")
        return
    if sys.argv[1:] == ["trainer"]:
        voice = get_settings().trainer_voice
        for key, text in distress.MESSAGES.items():
            path = PUBLIC / distress.AUDIO[key].lstrip("/")
            path.write_bytes(await deepgram.speak(text, voice))
            print(f"saved {path} ({voice})")
        return
    OUT.mkdir(exist_ok=True)
    if sys.argv[1:] == ["cartesia"]:
        s = get_settings()
        audio = b"".join([c async for c in cartesia.speak_stream(CARTESIA_LINE)])
        save(f"cartesia-{s.cartesia_voice_id[:8]}-speed{s.cartesia_speed}", audio)
        return
    for voice in DEEPGRAM_VOICES:
        save(voice, await deepgram.speak(DEEPGRAM_LINE, voice))


if __name__ == "__main__":
    asyncio.run(main())
