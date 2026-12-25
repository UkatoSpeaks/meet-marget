"""Deepgram and Cartesia credit warnings, for the debug panel and the backend log only.

Checked in the background every 10 minutes, never on a turn. Deepgram's real balance is used
when the API key has the billing:read scope; otherwise, and always for Cartesia (its credit API
needs an admin key), we count our own use since the server started and label it "estimate".
Those counts reset when the server restarts, so they lean optimistic.
"""

import asyncio
import logging
from typing import Literal

from pydantic import BaseModel

from app import cost
from app.config import get_settings
from app.providers import http

log = logging.getLogger(__name__)

CHECK_SECONDS = 600  # at most every 10 minutes
THRESHOLDS = (50, 20, 5)  # percent left; warn once as each is crossed
SWITCH_AT = 5  # percent of Cartesia credit left at which Margaret's voice moves to Deepgram


class Credit(BaseModel):
    service: Literal["Deepgram", "Cartesia"]
    left: float
    units: Literal["USD", "credits"]
    percent: float
    sessions: int  # about how many typical sessions are left
    source: Literal["api", "estimate"]
    warning: int | None = None  # the lowest threshold crossed, e.g. 20 means 20% or less left


class Status(BaseModel):
    checked: bool = False
    credits: list[Credit] = []
    cartesia_switched: bool = False  # Margaret is on Deepgram because Cartesia is low


# Our own counts since the server started.
used = {"deepgram_usd": 0.0, "cartesia_chars": 0}
status = Status()
_warned: dict[str, int] = {}  # service -> lowest threshold already logged
_project_id: str | None = None
_balance_api = True  # set False after a 403, so we stop asking every 10 minutes


def add_deepgram(usd: float) -> None:
    used["deepgram_usd"] += usd


def add_cartesia(chars: int) -> None:
    used["cartesia_chars"] += chars


def cartesia_switched() -> bool:
    """True when Cartesia is low and the switch to Deepgram is allowed by settings."""
    return status.cartesia_switched and get_settings().cartesia_low_credit_fallback


def warning_level(percent: float) -> int | None:
    crossed = [t for t in THRESHOLDS if percent <= t]
    return min(crossed) if crossed else None


async def _deepgram_balance() -> float | None:
    """Real USD balance, or None if the key can't read billing."""
    global _project_id, _balance_api
    if not _balance_api:
        return None
    headers = {"Authorization": f"Token {get_settings().deepgram_api_key.get_secret_value()}"}
    try:
        if _project_id is None:
            r = await http.client().get("https://api.deepgram.com/v1/projects", headers=headers)
            r.raise_for_status()
            _project_id = r.json()["projects"][0]["project_id"]
        r = await http.client().get(f"https://api.deepgram.com/v1/projects/{_project_id}/balances", headers=headers)
        if r.status_code in (401, 403):
            log.info("deepgram key has no billing:read scope; using our own estimate")
            _balance_api = False
            return None
        r.raise_for_status()
        return sum(float(b["amount"]) for b in r.json()["balances"] if b.get("units", "usd").lower() == "usd")
    except Exception as e:  # a failed check must never affect the app
        log.warning("deepgram balance check failed: %s", type(e).__name__)
        return None


def _credit(service, left: float, total: float, units, per_session: float, source) -> Credit:
    percent = max(0.0, left) / total * 100 if total > 0 else 0.0
    sessions = int(max(0.0, left) / per_session) if per_session > 0 else 0
    return Credit(
        service=service, left=round(left, 2), units=units, percent=round(percent, 1),
        sessions=sessions, source=source, warning=warning_level(percent),
    )


def _log(c: Credit) -> None:
    label = "" if c.source == "api" else " (estimate)"
    amount = f"${c.left:.2f}" if c.units == "USD" else f"{c.left:.0f} credits"
    log.info("%s credit: %s left%s, %.1f%%, about %d sessions", c.service, amount, label, c.percent, c.sessions)
    if c.warning is not None and c.warning < _warned.get(c.service, 101):
        _warned[c.service] = c.warning
        log.warning("%s credit at or below %d%%: %s left%s, about %d sessions", c.service, c.warning, amount, label, c.sessions)


async def check() -> Status:
    """Recompute both balances, log them, and update the cached status. Never called on a turn."""
    global status
    s = get_settings()
    tts_key = cost.tts_price_key(s.tts_provider, s.margaret_voice)
    real = await _deepgram_balance()
    deepgram = _credit(
        "Deepgram",
        real if real is not None else s.deepgram_credit_usd - used["deepgram_usd"],
        real if real is not None and real > s.deepgram_credit_usd else s.deepgram_credit_usd,
        "USD",
        cost.typical_deepgram_session_usd(tts_key),
        "api" if real is not None else "estimate",
    )
    cartesia = _credit(
        "Cartesia",
        s.cartesia_monthly_credits - used["cartesia_chars"],
        s.cartesia_monthly_credits,
        "credits",
        cost.TYPICAL_CARTESIA_SESSION_CREDITS,
        "estimate",
    )
    for c in (deepgram, cartesia):
        _log(c)
    switched = cartesia.percent <= SWITCH_AT
    if switched and not status.cartesia_switched:
        if s.cartesia_low_credit_fallback:
            log.warning("Cartesia credit at or below %d%%: Margaret's voice switches to Deepgram", SWITCH_AT)
        else:
            log.warning("Cartesia credit at or below %d%%, but CARTESIA_LOW_CREDIT_FALLBACK is off", SWITCH_AT)
    status = Status(checked=True, credits=[deepgram, cartesia], cartesia_switched=switched)
    return status


async def run_forever() -> None:
    while True:
        try:
            await check()
        except Exception as e:  # keep the loop alive whatever happens
            log.warning("credit check failed: %s", type(e).__name__)
        await asyncio.sleep(CHECK_SECONDS)
