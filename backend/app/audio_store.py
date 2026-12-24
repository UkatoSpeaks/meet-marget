"""Short-lived in-memory audio for streamed replies.

POST /api/turn starts text-to-speech straight away and returns an id; GET /api/audio/{id}
streams the chunks as Deepgram sends them. Every GET of the same id reads one shared
buffer, so a browser that requests the audio twice (Safari does) never pays for TTS twice.
"""

import asyncio
import logging
import secrets
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from app.providers import deepgram

log = logging.getLogger(__name__)

TTL_SECONDS = 60


@dataclass
class AudioJob:
    created: float = field(default_factory=time.monotonic)
    chunks: list[bytes] = field(default_factory=list)
    done: bool = False
    failed: bool = False
    changed: asyncio.Condition = field(default_factory=asyncio.Condition)
    task: asyncio.Task | None = None

    async def _add(self, chunk: bytes | None = None, *, done: bool = False, failed: bool = False) -> None:
        async with self.changed:
            if chunk:
                self.chunks.append(chunk)
            self.done = self.done or done
            self.failed = self.failed or failed
            self.changed.notify_all()

    async def first_chunk(self) -> None:
        """Wait until audio starts flowing or the job ends, so errors can still become a 502."""
        async with self.changed:
            await self.changed.wait_for(lambda: self.chunks or self.done)

    async def stream(self) -> AsyncIterator[bytes]:
        i = 0
        while True:
            async with self.changed:
                await self.changed.wait_for(lambda: len(self.chunks) > i or self.done)
                new, finished = self.chunks[i:], self.done
            for chunk in new:
                yield chunk
            i += len(new)
            if finished and i == len(self.chunks):
                return


_jobs: dict[str, AudioJob] = {}


def _sweep() -> None:
    now = time.monotonic()
    for key in [k for k, j in _jobs.items() if now - j.created > TTL_SECONDS]:
        job = _jobs.pop(key)
        if job.task and not job.task.done():
            job.task.cancel()


async def _produce(job: AudioJob, text: str, voice: str) -> None:
    try:
        async for chunk in deepgram.speak_stream(text, voice):
            await job._add(chunk)
        await job._add(done=True)
    except Exception as e:  # any failure must still release waiting readers
        log.warning("tts stream failed: %s", type(e).__name__)
        await job._add(done=True, failed=True)


def start(text: str, voice: str) -> str:
    """Begin TTS in the background and return an unguessable id. The text never goes in a URL."""
    _sweep()
    audio_id = secrets.token_urlsafe(16)
    job = AudioJob()
    job.task = asyncio.create_task(_produce(job, text, voice))
    _jobs[audio_id] = job
    return audio_id


def get(audio_id: str) -> AudioJob | None:
    _sweep()
    return _jobs.get(audio_id)
