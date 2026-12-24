import logging

import httpx

log = logging.getLogger(__name__)

# One shared client keeps TLS connections warm between turns, which matters for the 3 s target.
_client: httpx.AsyncClient | None = None


class ProviderError(Exception):
    """An outside service failed. The message is safe to log: no keys, no user text."""


class RateLimited(ProviderError):
    pass


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0))
    return _client


async def post(name: str, url: str, **kwargs) -> httpx.Response:
    """POST with one retry on timeouts, network errors and 5xx. 429 and other 4xx are not retried."""
    for attempt in (1, 2):
        try:
            r = await client().post(url, **kwargs)
        except httpx.TransportError as e:
            log.warning("%s attempt %d failed: %s", name, attempt, type(e).__name__)
            if attempt == 2:
                raise ProviderError(f"{name} unreachable") from None
            continue
        if r.status_code == 429:
            raise RateLimited(f"{name} rate limited")
        if r.status_code >= 500 and attempt == 1:
            log.warning("%s attempt 1 got %d, retrying", name, r.status_code)
            continue
        if r.status_code >= 400:
            raise ProviderError(f"{name} returned {r.status_code}")
        return r
    raise AssertionError("unreachable")
