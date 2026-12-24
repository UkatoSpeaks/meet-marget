from collections.abc import AsyncIterator

import httpx

from app.config import get_settings
from app.providers.http import ProviderError, client, post

BASE = "https://api.deepgram.com"


def _auth() -> dict[str, str]:
    return {"Authorization": f"Token {get_settings().deepgram_api_key.get_secret_value()}"}


async def transcribe(audio: bytes, content_type: str) -> tuple[str, list[dict]]:
    """Returns (transcript, words). Words carry start/end seconds for the pace check."""
    params = {"model": get_settings().stt_model, "language": "en-AU", "smart_format": "true"}
    r = await post(
        "deepgram-stt",
        f"{BASE}/v1/listen",
        params=params,
        headers={**_auth(), "Content-Type": content_type},
        content=audio,
    )
    try:
        alt = r.json()["results"]["channels"][0]["alternatives"][0]
    except (KeyError, IndexError, ValueError):
        raise ProviderError("deepgram-stt returned an unexpected shape") from None
    return alt.get("transcript", "").strip(), alt.get("words", [])


async def speak_stream(text: str, voice: str) -> AsyncIterator[bytes]:
    """Yields mp3 chunks as Deepgram generates them. Retries once, but only before any audio is sent."""
    # Flux voices are served from /v2, Aura voices from /v1; both return mp3 with just encoding set.
    version = "v2" if voice.startswith("flux-") else "v1"
    sent = False
    for attempt in (1, 2):
        try:
            async with client().stream(
                "POST",
                f"{BASE}/{version}/speak",
                params={"model": voice, "encoding": "mp3"},
                headers={**_auth(), "Content-Type": "application/json"},
                json={"text": text[:2000]},  # REST limit per request
            ) as r:
                if r.status_code >= 500 and attempt == 1:
                    continue
                if r.status_code >= 400:
                    raise ProviderError(f"deepgram-tts returned {r.status_code}")
                async for chunk in r.aiter_bytes():
                    sent = True
                    yield chunk
                return
        except httpx.TransportError as e:
            if sent or attempt == 2:
                raise ProviderError(f"deepgram-tts failed: {type(e).__name__}") from None


async def speak(text: str, voice: str) -> bytes:
    return b"".join([c async for c in speak_stream(text, voice)])
