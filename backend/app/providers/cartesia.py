from collections.abc import AsyncIterator

from app.config import get_settings
from app.providers.http import stream_post

URL = "https://api.cartesia.ai/tts/bytes"


async def speak_stream(text: str) -> AsyncIterator[bytes]:
    """Yields Margaret's mp3 from Cartesia as it arrives."""
    s = get_settings()
    assert s.cartesia_api_key is not None
    async for chunk in stream_post(
        "cartesia-tts",
        URL,
        headers={
            "Authorization": f"Bearer {s.cartesia_api_key.get_secret_value()}",
            "Cartesia-Version": s.cartesia_version,
        },
        json={
            "model_id": s.cartesia_model,
            "transcript": text,
            "voice": {"id": s.cartesia_voice_id},
            "locale": "en-AU",
            "generation_config": {"speed": s.cartesia_speed},
            # Small mp3 for speech: less to download before she starts talking.
            "output_format": {"container": "mp3", "sample_rate": 24000, "bit_rate": 64000},
        },
    ):
        yield chunk
