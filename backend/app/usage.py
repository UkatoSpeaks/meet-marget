"""Turn limits, so a public link can't drain the free credits: per IP per hour, and per day for the whole app."""

import time
from collections import deque
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import Request

PER_IP_PER_HOUR = 60
FEEDBACK_PER_IP_PER_HOUR = 10  # each report is one or two LLM calls
HOUR = 3600
DAY_ZONE = ZoneInfo("Australia/Melbourne")  # the daily count resets at midnight where Margaret lives


def client_ip(request: Request) -> str:
    """The student's IP. On Render requests arrive through a proxy, so the socket address is the proxy's."""
    # shortcut: Render's docs don't say whether its proxy overwrites a client-sent X-Forwarded-For, so the
    # first entry may be spoofable. That only lets someone dodge the per-IP limit; the daily cap still
    # holds. Upgrade to the proxy-added entry once a deployed header echo confirms Render's behaviour.
    first = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return first or (request.client.host if request.client else "unknown")


class Limiter:
    """In memory, for one server process. shortcut: counts reset on restart or redeploy; fine for one free instance."""

    def __init__(self, per_day: int | None, per_ip_per_hour: int = PER_IP_PER_HOUR) -> None:
        self.per_day = per_day
        self.per_ip = per_ip_per_hour
        self._hits: dict[str, deque[float]] = {}
        self._day: date | None = None
        self._today = 0

    def allow(self, ip: str, now: float | None = None) -> bool:
        """Count one turn and return True, or return False without counting if a limit is reached."""
        now = time.time() if now is None else now
        day = datetime.fromtimestamp(now, DAY_ZONE).date()
        if day != self._day:
            self._day, self._today = day, 0
            # Once a day, forget IPs quiet for an hour, so the table doesn't grow forever.
            self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > now - HOUR}
        hits = self._hits.setdefault(ip, deque())
        while hits and hits[0] <= now - HOUR:
            hits.popleft()
        if len(hits) >= self.per_ip or (self.per_day is not None and self._today >= self.per_day):
            return False
        hits.append(now)
        self._today += 1
        return True
