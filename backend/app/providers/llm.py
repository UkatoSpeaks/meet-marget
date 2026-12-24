import asyncio
import logging

from app.config import get_settings
from app.models import Line
from app.providers.http import ProviderError, RateLimited, post

log = logging.getLogger(__name__)

GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ = "https://api.groq.com/openai/v1/chat/completions"


class LimitReached(RateLimited):
    """Gemini is rate limited and there is no Groq key to fall back on."""


async def _gemini(system: str, lines: list[Line], model: str) -> str:
    s = get_settings()
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [
            {"role": "user" if l.role == "student" else "model", "parts": [{"text": l.text}]}
            for l in lines
        ],
        "generationConfig": {
            "maxOutputTokens": 300,
            "thinkingConfig": {"thinkingLevel": "MINIMAL"},  # lowest the 3.5 models allow
        },
    }
    r = await post(
        "gemini",
        GEMINI.format(model=model),
        headers={"x-goog-api-key": s.gemini_api_key.get_secret_value()},
        json=body,
    )
    try:
        parts = r.json()["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, ValueError):
        raise ProviderError("gemini returned no candidate") from None
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not text:
        raise ProviderError("gemini returned empty text")
    return text


async def _groq(system: str, lines: list[Line]) -> str:
    s = get_settings()
    assert s.groq_api_key is not None
    messages = [{"role": "system", "content": system}] + [
        {"role": "user" if l.role == "student" else "assistant", "content": l.text} for l in lines
    ]
    r = await post(
        "groq",
        GROQ,
        headers={"Authorization": f"Bearer {s.groq_api_key.get_secret_value()}"},
        json={
            "model": s.fallback_model,
            "messages": messages,
            "reasoning_effort": "low",
            "include_reasoning": False,
            "max_completion_tokens": 512,  # reasoning tokens count against this
        },
    )
    try:
        text = (r.json()["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, ValueError):
        raise ProviderError("groq returned an unexpected shape") from None
    if not text:
        raise ProviderError("groq returned empty text")
    return text


GEMINI_HEDGE_SECONDS = 2.5


async def chat(system: str, lines: list[Line]) -> tuple[str, str]:
    """Returns (reply, provider). Gemini first; Groq only if its key is set.

    With Groq available, a Gemini call slower than 2.5 s is abandoned for Groq: a fast
    reply matters more than which model wrote it. Without Groq, Gemini gets its full timeout.
    """
    s = get_settings()
    try:
        if not s.groq_api_key:
            return await _gemini(system, lines, s.fast_model), "gemini"
        return await asyncio.wait_for(_gemini(system, lines, s.fast_model), GEMINI_HEDGE_SECONDS), "gemini"
    except RateLimited:
        if not s.groq_api_key:
            raise LimitReached("gemini rate limited, no fallback configured") from None
        log.warning("gemini rate limited, using groq")
    except TimeoutError:
        log.warning("gemini slower than %.1fs, using groq", GEMINI_HEDGE_SECONDS)
    except ProviderError as e:
        if not s.groq_api_key:
            raise
        log.warning("gemini failed (%s), using groq", e)
    return await _groq(system, lines), "groq"
