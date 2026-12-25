import logging
from collections.abc import AsyncIterator

from app.config import get_settings
from app import credits
from app.providers import cartesia, deepgram
from app.providers.http import ProviderError

log = logging.getLogger(__name__)


def provider_now() -> str:
    """Which provider Margaret's next line will try first: "cartesia" or "deepgram"."""
    s = get_settings()
    if s.tts_provider != "cartesia":
        return "deepgram"
    if not (s.cartesia_api_key and s.cartesia_voice_id):
        log.warning("TTS_PROVIDER=cartesia but CARTESIA_API_KEY or CARTESIA_VOICE_ID is missing, using deepgram")
        return "deepgram"
    if credits.cartesia_switched():
        return "deepgram"  # under 5% Cartesia credit; logged once by the credit check
    return "cartesia"


async def margaret_stream(text: str) -> AsyncIterator[bytes]:
    """Margaret's voice from the chosen provider, falling back to Deepgram.

    Cartesia does not document its out-of-credits status, so any Cartesia error counts as a
    reason to fall back. Once audio has started we cannot switch voices mid-sentence.
    """
    s = get_settings()
    if provider_now() == "cartesia":
        sent = False
        try:
            async for chunk in cartesia.speak_stream(text):
                sent = True
                yield chunk
            credits.add_cartesia(len(text))  # Cartesia only bills successful requests
            return
        except ProviderError as e:
            if sent:
                raise
            log.warning("cartesia failed (%s), using deepgram", e)
    async for chunk in deepgram.speak_stream(text, s.margaret_voice):
        yield chunk
