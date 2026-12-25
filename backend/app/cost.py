"""Estimated cost per turn and per session at normal paid prices, even though we run on free tiers.

Providers record what they used (tokens, audio seconds) into a per-request list held in a
context variable, so no call signature changes. Text-to-speech runs after the response, so it
is priced from the reply's length and the configured provider. Prerecorded lines cost nothing.
"""

from contextvars import ContextVar
from dataclasses import dataclass

# All USD. Source and date checked beside each price; see AGENTS.md for the full table.
STT_PER_MINUTE = 0.0043  # Deepgram Nova-3, https://deepgram.com/pricing, checked 2026-12-24
TTS_PER_1K_CHARS = {
    "aura-2": 0.030,  # Deepgram Aura-2, https://deepgram.com/pricing, checked 2026-12-24
    "flux": 0.045,  # Deepgram Flux, https://deepgram.com/pricing, checked 2026-12-24
    "cartesia": 0.050,  # Cartesia Pro plan rate, https://cartesia.ai/pricing, checked 2026-12-24
}
LLM_PER_1M_TOKENS = {  # (input, output)
    # https://aistudio.google.com/docs/models/gemini-3.5-flash-lite, checked 2026-12-24
    "gemini-3.5-flash-lite": (0.30, 2.50),
    # https://console.groq.com/docs/models, checked 2026-12-24
    "openai/gpt-oss-120b": (0.33, 0.71),
}

# A typical session, for "about how many sessions are left". A guess, labelled as an estimate.
TYPICAL_TURNS = 10
TYPICAL_STUDENT_SECONDS = 6
TYPICAL_SESSION_TTS_CHARS = 2000  # assumed until there is real data; Cartesia bills 1 credit per character


@dataclass
class Use:
    service: str  # "Gemini", "Groq", "Deepgram speech-to-text", ...
    usd: float


_usage: ContextVar[list[Use] | None] = ContextVar("usage", default=None)


def start() -> list[Use]:
    """Begin collecting for this request. Tasks it creates share the same list."""
    uses: list[Use] = []
    _usage.set(uses)
    return uses


def _add(service: str, usd: float) -> None:
    uses = _usage.get()
    if uses is not None:  # scripts and tests that never called start() just aren't counted
        uses.append(Use(service, usd))


def record_llm(model: str, input_tokens: int, output_tokens: int) -> None:
    price_in, price_out = LLM_PER_1M_TOKENS.get(model, (0.0, 0.0))  # unpriced model counts as 0
    service = "Groq" if "/" in model else "Gemini"
    _add(service, (input_tokens * price_in + output_tokens * price_out) / 1_000_000)


def record_stt(seconds: float) -> None:
    _add("Deepgram speech-to-text", seconds / 60 * STT_PER_MINUTE)


def tts_price_key(provider: str, voice: str) -> str:
    if provider == "cartesia":
        return "cartesia"
    return "flux" if voice.startswith("flux-") else "aura-2"


def tts_use(chars: int, price_key: str) -> Use:
    service = "Cartesia text-to-speech" if price_key == "cartesia" else "Deepgram text-to-speech"
    return Use(service, chars / 1000 * TTS_PER_1K_CHARS[price_key])


def summarise(uses: list[Use]) -> dict[str, float]:
    """USD by service, rounded to a hundredth of a cent."""
    out: dict[str, float] = {}
    for u in uses:
        out[u.service] = out.get(u.service, 0.0) + u.usd
    return {k: round(v, 6) for k, v in out.items()}


def deepgram_usd(costs: dict[str, float]) -> float:
    return sum(v for k, v in costs.items() if k.startswith("Deepgram"))


def typical_deepgram_session_usd(tts_key: str) -> float:
    stt = TYPICAL_TURNS * TYPICAL_STUDENT_SECONDS / 60 * STT_PER_MINUTE
    tts = 0.0 if tts_key == "cartesia" else TYPICAL_SESSION_TTS_CHARS / 1000 * TTS_PER_1K_CHARS[tts_key]
    return stt + tts


TYPICAL_CARTESIA_SESSION_CREDITS = TYPICAL_SESSION_TTS_CHARS
