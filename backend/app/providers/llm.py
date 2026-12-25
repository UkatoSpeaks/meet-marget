import asyncio
import logging

from app import cost
from app.config import get_settings
from app.models import Line
from app.providers.http import ProviderError, RateLimited, post

log = logging.getLogger(__name__)

GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ = "https://api.groq.com/openai/v1/chat/completions"


class LimitReached(RateLimited):
    """Gemini is rate limited and there is no Groq key to fall back on."""


async def _gemini(
    system: str,
    lines: list[Line],
    model: str,
    json_mode: bool = False,
    max_tokens: int = 300,
) -> str:
    s = get_settings()
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [
            {"role": "user" if l.role == "student" else "model", "parts": [{"text": l.text}]}
            for l in lines
        ],
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            "thinkingConfig": {"thinkingLevel": "MINIMAL"},  # lowest the 3.5 models allow; 3.8 Flash rejects it
            **({"responseMimeType": "application/json"} if json_mode else {}),
        },
    }
    r = await post(
        "gemini",
        GEMINI.format(model=model),
        headers={"x-goog-api-key": s.gemini_api_key.get_secret_value()},
        json=body,
    )
    try:
        data = r.json()
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, ValueError):
        raise ProviderError("gemini returned no candidate") from None
    um = data.get("usageMetadata", {})
    # Thinking tokens are billed as output.
    cost.record_llm(model, um.get("promptTokenCount", 0), um.get("candidatesTokenCount", 0) + um.get("thoughtsTokenCount", 0))
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not text:
        raise ProviderError("gemini returned empty text")
    return text


async def _groq(
    system: str, lines: list[Line], json_mode: bool = False, model: str | None = None, max_tokens: int = 512
) -> str:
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
            "model": model or s.fallback_model,
            "messages": messages,
            "reasoning_effort": "low",
            "include_reasoning": False,
            "max_completion_tokens": max_tokens,  # reasoning tokens count against this
            **({"response_format": {"type": "json_object"}} if json_mode else {}),
        },
    )
    try:
        data = r.json()
        text = (data["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, ValueError):
        raise ProviderError("groq returned an unexpected shape") from None
    usage = data.get("usage", {})  # completion tokens include reasoning
    cost.record_llm(model or s.fallback_model, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
    if not text:
        raise ProviderError("groq returned empty text")
    return text


GEMINI_HEDGE_SECONDS = 1.5  # Margaret's reply; callers can pass their own


async def chat(
    system: str,
    lines: list[Line],
    json_mode: bool = False,
    hedge_seconds: float | None = None,
    groq_model: str | None = None,
    late: list[asyncio.Task] | None = None,
) -> tuple[str, str]:
    """Returns (reply, provider). Gemini first; Groq only if its key is set.

    With Groq available, a Gemini call still running after hedge_seconds gets Groq started alongside it
    rather than abandoned: whichever valid reply lands first wins and the other is cancelled.
    A Gemini error starts Groq at once. Without Groq, Gemini gets its full timeout.
    json_mode asks both for a JSON object; the caller still validates it. groq_model overrides
    FALLBACK_MODEL. If late is given and Groq wins while Gemini is still running, Gemini is left
    running and appended to late: the caller owns it and must read or cancel it.
    """
    s = get_settings()
    gemini = asyncio.create_task(_gemini(system, lines, s.fast_model, json_mode))
    if not s.groq_api_key:
        try:
            return await gemini, "gemini"
        except RateLimited:
            raise LimitReached("gemini rate limited, no fallback configured") from None

    names = {gemini: "gemini"}
    hedge = GEMINI_HEDGE_SECONDS if hedge_seconds is None else hedge_seconds
    done, pending = await asyncio.wait({gemini}, timeout=hedge)
    if done:
        if gemini.exception() is None:
            return gemini.result(), "gemini"
        log.warning("gemini failed (%s), using groq", gemini.exception())
    else:
        log.warning("gemini slower than %.1fs, starting groq alongside", hedge)
    groq = asyncio.create_task(_groq(system, lines, json_mode, groq_model))
    names[groq] = "groq"
    pending.add(groq)

    error: BaseException | None = None
    try:
        while pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if task.exception() is None:
                    if late is not None and names[task] == "groq" and gemini in pending:
                        pending.discard(gemini)  # not cancelled below: handed to the caller
                        late.append(gemini)
                    return task.result(), names[task]
                error = task.exception()
                log.warning("%s failed (%s)", names[task], error)
        assert error is not None
        raise error
    finally:
        for task in pending:
            task.cancel()
