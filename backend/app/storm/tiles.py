"""Bounded radar tile proxy.

MapLibre needs XYZ tiles, but the STORM archive stores provider URLs: IEM XYZ
templates and nowCOAST WMS GetMap URLs. The browser never contacts a provider,
so this module turns a stored frame into a fixed 256px tile request, restricts
it to the two catalogued origins, and caches the result in a bounded
in-process LRU shared by every API worker thread.

Only stored frames can be requested. A caller cannot invent a timestamp, a
layer, or an origin, and a tile never exceeds 2 MiB.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import quote, urlsplit

import httpx

from app.storm.protection import TILE_GUARD, ProviderGuardError

NOWCOAST_HOST = "nowcoast.noaa.gov"
IEM_HOST = "mesonet.agron.iastate.edu"
ALLOWED_HOSTS = frozenset({NOWCOAST_HOST, IEM_HOST})
NOWCOAST_WMS = f"https://{NOWCOAST_HOST}/geoserver/observations/weather_radar/wms"
MAX_ZOOM = 10
TILE_SIZE = 256
MAX_BYTES = 2 * 1024 * 1024
CACHE_ENTRIES = 512
CACHE_TTL_SECONDS = 6 * 60 * 60
CACHE_MAX_BYTES = 64 * 1024 * 1024
MAX_CONCURRENT_FETCHES = 8
MAX_ATTEMPTS = 1


class TileUnavailable(Exception):
    """A tile could not be built or fetched from an allowlisted origin."""


@dataclass(frozen=True)
class CachedTile:
    body: bytes
    content_type: str
    stored_at: float


class TileCache:
    """Thread-safe LRU with a TTL and a hard byte budget.

    Radar frames are immutable once stamped. Limiting entries alone is not a
    memory bound: 512 maximum-size tiles could occupy about 1 GiB, above the
    API container limit. Oversized tiles are ignored rather than retained.
    """

    def __init__(
        self, entries: int, ttl_seconds: int, max_bytes: int | None = None
    ) -> None:
        self.entries = entries
        self.ttl_seconds = ttl_seconds
        self.max_bytes = max_bytes
        self._items: OrderedDict[str, CachedTile] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def get(self, key: str) -> CachedTile | None:
        now = time.monotonic()
        with self._lock:
            tile = self._items.get(key)
            if tile is None:
                return None
            if now - tile.stored_at > self.ttl_seconds:
                self._bytes -= len(tile.body)
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return tile

    def put(self, key: str, tile: CachedTile) -> None:
        size = len(tile.body)
        if self.max_bytes is not None and size > self.max_bytes:
            return
        with self._lock:
            previous = self._items.pop(key, None)
            if previous is not None:
                self._bytes -= len(previous.body)
            self._items[key] = tile
            self._bytes += size
            while len(self._items) > self.entries or (
                self.max_bytes is not None and self._bytes > self.max_bytes
            ):
                _, evicted = self._items.popitem(last=False)
                self._bytes -= len(evicted.body)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._bytes = 0

    @property
    def size_bytes(self) -> int:
        with self._lock:
            return self._bytes

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


CACHE = TileCache(CACHE_ENTRIES, CACHE_TTL_SECONDS, CACHE_MAX_BYTES)
_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENT_FETCHES)
_KEY_LOCKS: dict[str, threading.Lock] = {}
_KEY_LOCKS_LOCK = threading.Lock()
_CLIENT: httpx.Client | None = None
_CLIENT_LOCK = threading.Lock()


def _key_lock(key: str) -> threading.Lock:
    with _KEY_LOCKS_LOCK:
        return _KEY_LOCKS.setdefault(key, threading.Lock())


def _drop_key_lock(key: str, lock: threading.Lock) -> None:
    with _KEY_LOCKS_LOCK:
        if _KEY_LOCKS.get(key) is lock:
            _KEY_LOCKS.pop(key, None)


def _client() -> httpx.Client:
    global _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None:
            _CLIENT = httpx.Client(
                follow_redirects=False,
                trust_env=False,
                limits=httpx.Limits(
                    max_connections=MAX_CONCURRENT_FETCHES,
                    max_keepalive_connections=MAX_CONCURRENT_FETCHES,
                ),
            )
        return _CLIENT


def tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """Return EPSG:4326 west, south, east, north for a Web Mercator tile."""
    if not 0 <= z <= MAX_ZOOM:
        raise TileUnavailable("invalid_zoom")
    span = 2**z
    if not (0 <= x < span and 0 <= y < span):
        raise TileUnavailable("invalid_tile")
    west = x / span * 360 - 180
    east = (x + 1) / span * 360 - 180
    north = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / span))))
    south = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / span))))
    return west, south, east, north


def nowcoast_tile_url(layer: str, frame_time: datetime, z: int, x: int, y: int) -> str:
    west, south, east, north = tile_bounds(z, x, y)
    stamp = frame_time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    bbox = f"{west:.6f},{south:.6f},{east:.6f},{north:.6f}"
    return (
        f"{NOWCOAST_WMS}?service=WMS&version=1.3.0&request=GetMap"
        f"&layers={quote(layer, safe='')}&styles=&crs=CRS%3A84"
        f"&bbox={bbox}&width={TILE_SIZE}&height={TILE_SIZE}"
        "&format=image%2Fpng&transparent=true"
        f"&time={quote(stamp, safe='')}"
    )


def iem_tile_url(template: str, z: int, x: int, y: int) -> str:
    if not 0 <= z <= MAX_ZOOM:
        raise TileUnavailable("invalid_zoom")
    if not (0 <= x < 2**z and 0 <= y < 2**z):
        raise TileUnavailable("invalid_tile")
    if "{z}" not in template or "{x}" not in template or "{y}" not in template:
        raise TileUnavailable("invalid_template")
    return template.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))


def upstream_url(
    *,
    provider: str,
    product: str,
    frame_url: str,
    frame_time: datetime,
    z: int,
    x: int,
    y: int,
) -> str:
    if provider == "nowcoast":
        return nowcoast_tile_url(product, frame_time, z, x, y)
    if provider == "iem":
        return iem_tile_url(frame_url, z, x, y)
    raise TileUnavailable("unknown_provider")


def _validate(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise TileUnavailable("origin_not_allowed")
    if parts.port not in (None, 443):
        raise TileUnavailable("origin_not_allowed")


def _download(url: str, user_agent: str, timeout: float) -> CachedTile:
    _validate(url)
    with _SEMAPHORE:
        try:
            with _client().stream(
                "GET",
                url,
                headers={"User-Agent": user_agent, "Accept": "image/png"},
                timeout=timeout,
            ) as response:
                if response.status_code != 200:
                    raise TileUnavailable(f"upstream_{response.status_code}")
                content_type = response.headers.get("content-type", "")
                if content_type.split(";")[0].strip().lower() != "image/png":
                    raise TileUnavailable("unexpected_content_type")
                body = bytearray()
                for chunk in response.iter_bytes(chunk_size=32_768):
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        raise TileUnavailable("payload_too_large")
        except httpx.HTTPError as error:
            raise TileUnavailable("upstream_transport") from error
    if not body:
        raise TileUnavailable("empty_payload")
    return CachedTile(bytes(body), "image/png", time.monotonic())


def cache_key(
    provider: str, product: str, frame_time: datetime, z: int, x: int, y: int
) -> str:
    """A tile is immutable because its key pins the provider frame timestamp."""
    stamp = frame_time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return f"{provider}/{product}/{stamp}/{z}/{x}/{y}"


def cached(key: str) -> CachedTile | None:
    return CACHE.get(key)


def fetch_tile(
    key: str,
    *,
    provider: str,
    product: str,
    frame_url: str,
    frame_time: datetime,
    z: int,
    x: int,
    y: int,
    user_agent: str,
    timeout: float,
) -> CachedTile:
    hit = CACHE.get(key)
    if hit is not None:
        return hit
    lock = _key_lock(key)
    try:
        with lock:
            # A duplicate request may have completed while this one waited.
            hit = CACHE.get(key)
            if hit is not None:
                return hit
            url = upstream_url(
                provider=provider,
                product=product,
                frame_url=frame_url,
                frame_time=frame_time,
                z=z,
                x=x,
                y=y,
            )
            try:
                with TILE_GUARD.slot():
                    fetched = _download(url, user_agent, timeout)
            except ProviderGuardError as error:
                raise TileUnavailable(error.code) from error
            except TileUnavailable as error:
                if str(error).startswith("upstream") or str(error) == "timeout":
                    TILE_GUARD.penalty(error)
                raise
            CACHE.put(key, fetched)
            return fetched
    finally:
        _drop_key_lock(key, lock)
