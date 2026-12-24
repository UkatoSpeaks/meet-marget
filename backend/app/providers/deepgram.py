from app.config import get_settings
from app.providers.http import ProviderError, post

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


async def speak(text: str, voice: str) -> bytes:
    # Flux voices are served from /v2, Aura voices from /v1; both return mp3 with just encoding set.
    version = "v2" if voice.startswith("flux-") else "v1"
    r = await post(
        "deepgram-tts",
        f"{BASE}/{version}/speak",
        params={"model": voice, "encoding": "mp3"},
        headers={**_auth(), "Content-Type": "application/json"},
        json={"text": text[:2000]},  # REST limit per request
    )
    return r.content
