import pytest
from fastapi import HTTPException

from app.storm import atmosphere, intel, protection, tiles
from app.storm.api import _provider_http_error


@pytest.fixture(autouse=True)
def reset_guards():
    protection.reset_all()
    yield
    protection.reset_all()


def test_rolling_rate_limit_refuses_before_the_provider_is_called():
    guard = protection.ProviderGuard(
        "test", max_concurrent=1, requests_per_minute=2, daily_budget=10
    )
    with guard.slot():
        pass
    with guard.slot():
        pass
    with pytest.raises(protection.ProviderGuardError, match="rate_limited"):
        with guard.slot():
            pytest.fail("a rate-limited request reached the provider")


def test_daily_budget_is_bounded():
    guard = protection.ProviderGuard(
        "test", max_concurrent=1, requests_per_minute=10, daily_budget=1
    )
    with guard.slot():
        pass
    with pytest.raises(protection.ProviderGuardError, match="budget_exhausted"):
        with guard.slot():
            pytest.fail("an over-budget request reached the provider")


def test_provider_429_opens_a_cooldown():
    guard = protection.ProviderGuard(
        "test", max_concurrent=1, requests_per_minute=10, daily_budget=10
    )
    guard.penalty("http_429")
    with pytest.raises(protection.ProviderGuardError, match="cooldown"):
        with guard.slot():
            pytest.fail("a cooling-down request reached the provider")


def test_guard_error_becomes_an_explicit_intel_unavailable(monkeypatch):
    monkeypatch.setattr(intel.GEOCODE_GUARD, "requests_per_minute", 0)
    with pytest.raises(intel.IntelUnavailable, match="rate_limited"):
        intel.geocode("Paris", 6, user_agent="test", timeout=1)


def test_provider_limit_errors_surface_as_rate_limited_responses():
    limited = _provider_http_error(
        atmosphere.AtmosphereUnavailable("budget_exhausted"), "Atmosphere"
    )
    unavailable = _provider_http_error(
        atmosphere.AtmosphereUnavailable("upstream_500"), "Atmosphere"
    )
    assert isinstance(limited, HTTPException)
    assert limited.status_code == 429
    assert limited.headers and limited.headers["Retry-After"] == "30"
    assert unavailable.status_code == 503


def test_duplicate_tile_requests_are_coalesced(monkeypatch):
    calls = []

    def fake_download(url, user_agent, timeout):
        calls.append(url)
        return tiles.CachedTile(b"png", "image/png", __import__("time").monotonic())

    monkeypatch.setattr(tiles, "_download", fake_download)
    kwargs = {
        "provider": "iem",
        "product": "n0q",
        "frame_url": "https://mesonet.agron.iastate.edu/t/{z}/{x}/{y}.png",
        "frame_time": __import__("datetime").datetime(
            2026, 12, 8, tzinfo=__import__("datetime").UTC
        ),
        "z": 4,
        "x": 3,
        "y": 5,
        "user_agent": "test",
        "timeout": 5.0,
    }
    key = tiles.cache_key("iem", "n0q", kwargs["frame_time"], 4, 3, 5)
    first = tiles.fetch_tile(key, **kwargs)
    second = tiles.fetch_tile(key, **kwargs)
    assert first.body == second.body
    assert len(calls) == 1
