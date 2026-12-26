import os

from pydantic import ValidationError

from app.config import get_settings

try:  # fake keys only when there is no real .env, as in test_pipeline.py
    get_settings()
except ValidationError:
    os.environ.setdefault("DEEPGRAM_API_KEY", "test")
    os.environ.setdefault("GEMINI_API_KEY", "test")
from fastapi.testclient import TestClient

from app import main, usage

NOON = 1_798_419_600.0  # 2026-12-28 12:00 in Melbourne (AEDT, UTC+11)


def test_per_ip_hourly_limit():
    lim = usage.Limiter(per_day=1000, per_ip_per_hour=3)
    assert all(lim.allow("1.1.1.1", NOON + i) for i in range(3))
    assert not lim.allow("1.1.1.1", NOON + 10)
    assert lim.allow("2.2.2.2", NOON + 10), "another IP has its own allowance"


def test_hour_window_slides():
    lim = usage.Limiter(per_day=1000, per_ip_per_hour=2)
    assert lim.allow("ip", NOON) and lim.allow("ip", NOON + 1800)
    assert not lim.allow("ip", NOON + 3599)
    assert lim.allow("ip", NOON + 3600), "the first turn is an hour old now"
    assert not lim.allow("ip", NOON + 3601)


def test_refused_turns_are_not_counted():
    lim = usage.Limiter(per_day=1000, per_ip_per_hour=1)
    assert lim.allow("ip", NOON)
    for i in range(5):
        assert not lim.allow("ip", NOON + 60 + i)
    assert lim.allow("ip", NOON + 3600)


def test_daily_limit_for_whole_app_resets_at_melbourne_midnight():
    lim = usage.Limiter(per_day=2, per_ip_per_hour=100)
    assert lim.allow("a", NOON) and lim.allow("b", NOON + 1)
    assert not lim.allow("c", NOON + 2), "200 a day is for everyone together"
    assert lim.allow("c", NOON + 12 * 3600 + 1), "a new day in Melbourne"


def test_hourly_limit_holds_across_midnight():
    lim = usage.Limiter(per_day=1000, per_ip_per_hour=1)
    before = NOON + 12 * 3600 - 60  # 23:59
    assert lim.allow("ip", before)
    assert not lim.allow("ip", before + 120), "the new day must not reset the hour"


def test_client_ip_from_proxy_header():
    def req(headers: dict[str, str]):
        return main.Request({"type": "http", "headers": [(k.encode(), v.encode()) for k, v in headers.items()], "client": ("10.0.0.1", 5000)})

    assert usage.client_ip(req({"x-forwarded-for": "203.0.113.7, 10.1.2.3"})) == "203.0.113.7"
    assert usage.client_ip(req({})) == "10.0.0.1", "no proxy: the socket address"


def test_turn_route_returns_429_usage_limit(monkeypatch):
    monkeypatch.setattr(main, "limiter", usage.Limiter(per_day=1000, per_ip_per_hour=1))
    client = TestClient(main.app)
    send = lambda: client.post(  # noqa: E731
        "/api/turn",
        files={"audio": ("turn.webm", b"", "audio/webm")},
        data={"session": '{"transcript": []}'},
        headers={"x-forwarded-for": "198.51.100.4"},
    )
    assert send().json()["status"] == "empty"  # counted, then handled without paid calls
    r = send()
    assert r.status_code == 429 and r.json()["detail"] == "usage_limit"


def test_daily_limit_comes_from_settings():
    assert main.limiter.per_day == get_settings().max_turns_per_day


def test_feedback_limited_per_ip_with_no_daily_cap(monkeypatch):
    monkeypatch.setattr(main, "feedback_limiter", usage.Limiter(per_day=None, per_ip_per_hour=2))
    client = TestClient(main.app)
    short = {"transcript": []}  # under 4 student turns: answered without calling a model
    send = lambda ip: client.post("/api/feedback", json=short, headers={"x-forwarded-for": ip})  # noqa: E731
    assert send("198.51.100.9").status_code == 200
    assert send("198.51.100.9").status_code == 200
    r = send("198.51.100.9")
    assert r.status_code == 429 and r.json()["detail"] == "usage_limit"
    assert send("203.0.113.5").status_code == 200, "another IP has its own allowance"


def test_feedback_limit_is_ten_an_hour():
    assert main.feedback_limiter.per_ip == 10 and main.feedback_limiter.per_day is None
    lim = usage.Limiter(per_day=None, per_ip_per_hour=10)
    assert all(lim.allow("ip", NOON + i) for i in range(10)) and not lim.allow("ip", NOON + 11)
