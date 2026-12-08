"""Bounded on-demand location intelligence for STORM.

Geocoding and point forecasts are the only provider calls made outside the
worker. Both are restricted to Open-Meteo hosts, cached in process, coalesced
per key and validated before use. Stored NWS locations keep using the collector
archive; this module exists for arbitrary map points and place search.
"""

import json
import re
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx

from app.storm.http import SyncFetchError, fetch_sync_bounded
from app.storm.protection import GEOCODE_GUARD, POINT_GUARD, ProviderGuardError
from app.storm.providers import open_meteo
from app.storm.providers.base import ForecastPoint, StormDataError

GEOCODE_HOST = "geocoding-api.open-meteo.com"
FORECAST_HOST = "api.open-meteo.com"
GEOCODE_PATH = "/v1/search"
FORECAST_PATH = "/v1/forecast"
GEOCODE_TTL = timedelta(hours=24)
POINT_TTL = timedelta(minutes=10)
GEOCODE_MAX_BYTES = 512 * 1024
POINT_MAX_BYTES = 2 * 1024 * 1024
GEOCODE_CACHE_SIZE = 256
POINT_CACHE_SIZE = 128
TIMEZONE_RE = re.compile(r"^(auto|[A-Za-z][A-Za-z0-9_+\-/]{0,63})$")


class IntelUnavailable(Exception):
    """A bounded upstream lookup that cannot be served right now."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class GeocodePlace:
    identifier: int | None
    name: str
    admin1: str | None
    country: str | None
    country_code: str | None
    latitude: float
    longitude: float
    timezone: str | None
    population: int | None


@dataclass(frozen=True)
class GeocodeResult:
    query: str
    items: list[GeocodePlace]
    fetched_at: datetime
    cached: bool


@dataclass(frozen=True)
class PointForecast:
    latitude: float
    longitude: float
    timezone: str
    timezone_abbreviation: str | None
    utc_offset_seconds: int | None
    hourly: list[ForecastPoint]
    daily: list[ForecastPoint]
    model: str | None
    metadata: dict
    fetched_at: datetime
    cached: bool


@dataclass
class _Entry:
    value: object
    fetched_at: datetime
    expires_at: datetime


class _TTLCache:
    def __init__(self, size: int):
        self._size = size
        self._lock = threading.Lock()
        self._items: dict[str, _Entry] = {}
        self._key_locks: dict[str, threading.Lock] = {}

    def get(self, key: str, now: datetime) -> _Entry | None:
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                self._items.pop(key, None)
                return None
            return entry

    def set(self, key: str, entry: _Entry) -> None:
        with self._lock:
            if len(self._items) >= self._size:
                oldest = min(self._items, key=lambda item: self._items[item].fetched_at)
                self._items.pop(oldest, None)
                self._key_locks.pop(oldest, None)
            self._items[key] = entry

    def key_lock(self, key: str) -> threading.Lock:
        with self._lock:
            return self._key_locks.setdefault(key, threading.Lock())

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._key_locks.clear()


_geocode_cache = _TTLCache(GEOCODE_CACHE_SIZE)
_point_cache = _TTLCache(POINT_CACHE_SIZE)


def clear_caches() -> None:
    _geocode_cache.clear()
    _point_cache.clear()


def normalize_query(query: str) -> str:
    return " ".join(query.split()).strip()


def _now() -> datetime:
    return datetime.now(UTC)


def _fetch_json(
    url: str,
    *,
    timeout: float,
    max_bytes: int,
    user_agent: str,
) -> tuple[dict, int]:
    try:
        with httpx.Client(
            follow_redirects=False, trust_env=False, timeout=timeout
        ) as client:
            result = fetch_sync_bounded(
                client,
                url,
                timeout=timeout,
                headers={
                    "User-Agent": user_agent,
                    "Accept": "application/json",
                },
                max_bytes=max_bytes,
                allowed_hosts=frozenset({GEOCODE_HOST, FORECAST_HOST}),
                expected_content_type="application/json",
            )
    except SyncFetchError as error:
        raise IntelUnavailable(str(error)) from error
    try:
        payload = json.loads(result.body)
    except (ValueError, RecursionError) as error:
        raise IntelUnavailable("invalid_json") from error
    if not isinstance(payload, dict):
        raise IntelUnavailable("unexpected_schema")
    return payload, len(result.body)


def _place(value: object) -> GeocodePlace | None:
    if not isinstance(value, dict):
        return None
    name = value.get("name")
    latitude = value.get("latitude")
    longitude = value.get("longitude")
    if not isinstance(name, str) or not name.strip():
        return None
    if isinstance(latitude, bool) or not isinstance(latitude, (int, float)):
        return None
    if isinstance(longitude, bool) or not isinstance(longitude, (int, float)):
        return None
    if not -90 <= float(latitude) <= 90 or not -180 <= float(longitude) <= 180:
        return None
    identifier = value.get("id")
    population = value.get("population")
    timezone = value.get("timezone")
    admin1 = value.get("admin1")
    country = value.get("country")
    country_code = value.get("country_code")
    return GeocodePlace(
        identifier=identifier if isinstance(identifier, int) else None,
        name=name.strip()[:120],
        admin1=admin1.strip()[:120]
        if isinstance(admin1, str) and admin1.strip()
        else None,
        country=country.strip()[:96]
        if isinstance(country, str) and country.strip()
        else None,
        country_code=country_code.strip()[:2].upper()
        if isinstance(country_code, str) and country_code.strip()
        else None,
        latitude=float(latitude),
        longitude=float(longitude),
        timezone=timezone
        if isinstance(timezone, str) and TIMEZONE_RE.match(timezone)
        else None,
        population=population if isinstance(population, int) else None,
    )


def geocode(
    query: str,
    limit: int,
    *,
    user_agent: str,
    timeout: float,
) -> GeocodeResult:
    text = normalize_query(query)
    if len(text) < 2:
        raise IntelUnavailable("query_too_short")
    key = f"{text.lower()}|{limit}"
    now = _now()
    entry = _geocode_cache.get(key, now)
    if entry is not None:
        cached = entry.value
        assert isinstance(cached, GeocodeResult)
        return GeocodeResult(cached.query, cached.items, cached.fetched_at, True)
    with _geocode_cache.key_lock(key):
        entry = _geocode_cache.get(key, now)
        if entry is not None:
            cached = entry.value
            assert isinstance(cached, GeocodeResult)
            return GeocodeResult(cached.query, cached.items, cached.fetched_at, True)
        url = f"https://{GEOCODE_HOST}{GEOCODE_PATH}?" + urlencode(
            {
                "name": text,
                "count": limit,
                "language": "en",
                "format": "json",
            }
        )
        try:
            with GEOCODE_GUARD.slot():
                payload, _ = _fetch_json(
                    url,
                    timeout=timeout,
                    max_bytes=GEOCODE_MAX_BYTES,
                    user_agent=user_agent,
                )
        except ProviderGuardError as error:
            raise IntelUnavailable(error.code) from error
        except IntelUnavailable as error:
            GEOCODE_GUARD.penalty(error.code)
            raise
        raw = payload.get("results", [])
        if raw is None:
            raw = []
        if not isinstance(raw, list):
            raise IntelUnavailable("unexpected_schema")
        items = [place for value in raw[:limit] if (place := _place(value)) is not None]
        fetched_at = _now()
        result = GeocodeResult(text, items, fetched_at, False)
        _geocode_cache.set(
            key,
            _Entry(
                value=result,
                fetched_at=fetched_at,
                expires_at=fetched_at + GEOCODE_TTL,
            ),
        )
        return result


def _point_key(latitude: float, longitude: float, timezone: str) -> str:
    return f"{latitude:.3f},{longitude:.3f},{timezone}"


def point_forecast(
    latitude: float,
    longitude: float,
    *,
    timezone: str,
    model: str,
    user_agent: str,
    timeout: float,
) -> PointForecast:
    if not TIMEZONE_RE.match(timezone):
        raise IntelUnavailable("invalid_timezone")
    key = _point_key(latitude, longitude, timezone)
    now = _now()
    entry = _point_cache.get(key, now)
    if entry is not None:
        cached = entry.value
        assert isinstance(cached, PointForecast)
        return PointForecast(
            cached.latitude,
            cached.longitude,
            cached.timezone,
            cached.timezone_abbreviation,
            cached.utc_offset_seconds,
            cached.hourly,
            cached.daily,
            cached.model,
            cached.metadata,
            cached.fetched_at,
            True,
        )
    with _point_cache.key_lock(key):
        entry = _point_cache.get(key, now)
        if entry is not None:
            cached = entry.value
            assert isinstance(cached, PointForecast)
            return PointForecast(
                cached.latitude,
                cached.longitude,
                cached.timezone,
                cached.timezone_abbreviation,
                cached.utc_offset_seconds,
                cached.hourly,
                cached.daily,
                cached.model,
                cached.metadata,
                cached.fetched_at,
                True,
            )
        url = open_meteo.build_url(
            latitude,
            longitude,
            model=model,
            forecast_days=7,
            past_hours=24,
            timezone=timezone,
        )
        try:
            with POINT_GUARD.slot():
                payload, size = _fetch_json(
                    url,
                    timeout=timeout,
                    max_bytes=POINT_MAX_BYTES,
                    user_agent=user_agent,
                )
        except ProviderGuardError as error:
            raise IntelUnavailable(error.code) from error
        except IntelUnavailable as error:
            POINT_GUARD.penalty(error.code)
            raise
        try:
            batch = open_meteo.normalize(payload, requested_model=model)
        except StormDataError as error:
            raise IntelUnavailable(str(error)) from error
        metadata = {
            **batch.metadata,
            "payload_bytes": size,
            "requested_timezone": timezone,
        }
        fetched_at = _now()
        result = PointForecast(
            latitude=latitude,
            longitude=longitude,
            timezone=str(batch.metadata.get("timezone") or timezone),
            timezone_abbreviation=batch.metadata.get("timezone_abbreviation"),
            utc_offset_seconds=int(batch.metadata["utc_offset_seconds"])
            if isinstance(batch.metadata.get("utc_offset_seconds"), (int, float))
            else None,
            hourly=batch.hourly.points,
            daily=batch.daily.points,
            model=batch.hourly.model,
            metadata=metadata,
            fetched_at=fetched_at,
            cached=False,
        )
        _point_cache.set(
            key,
            _Entry(
                value=result,
                fetched_at=fetched_at,
                expires_at=fetched_at + POINT_TTL,
            ),
        )
        return result


def cache_sizes() -> dict[str, int]:
    return {
        "geocode": len(_geocode_cache._items),
        "point": len(_point_cache._items),
        "monotonic": time.monotonic(),
    }
