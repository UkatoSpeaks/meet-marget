import logging
from collections.abc import AsyncIterator

import httpx

log = logging.getLogger(__name__)

# One shared keep-alive client for every provider, so turns reuse warm TLS connections.
_client: httpx.AsyncClient | None = None


class ProviderError(Exception):
    """An outside service failed. The message is safe to log: no keys, no user text."""


class RateLimited(ProviderError):
    pass


def client() -> httpx.AsyncClient:
    """The shared client. The app creates it at startup; scripts get it on first use."""
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(15.0, connect=5.0),
            limits=httpx.Limits(max_keepalive_connections=20, keepalive_expiry=120),
        )
    return _client


async def close() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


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


async def stream_post(name: str, url: str, **kwargs) -> AsyncIterator[bytes]:
    """Yield the response body as it arrives. Retries once, but only before any bytes are sent."""
    sent = False
    for attempt in (1, 2):
        try:
            async with client().stream("POST", url, **kwargs) as r:
                if r.status_code == 429:
                    raise RateLimited(f"{name} rate limited")
                if r.status_code >= 500 and attempt == 1:
                    log.warning("%s attempt 1 got %d, retrying", name, r.status_code)
                    continue
                if r.status_code >= 400:
                    raise ProviderError(f"{name} returned {r.status_code}")
                async for chunk in r.aiter_bytes():
                    sent = True
                    yield chunk
                return
        except httpx.TransportError as e:
            if sent or attempt == 2:
                raise ProviderError(f"{name} failed: {type(e).__name__}") from None
