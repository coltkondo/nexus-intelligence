import time
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from app.storm import tiles


@pytest.fixture(autouse=True)
def clean_cache():
    tiles.CACHE.clear()
    yield
    tiles.CACHE.clear()


def test_tile_bounds_cover_the_world_at_zoom_zero():
    assert tiles.tile_bounds(0, 0, 0) == pytest.approx(
        (-180.0, -85.051129, 180.0, 85.051129), abs=1e-6
    )


def test_tile_bounds_match_web_mercator_quadrants():
    west, south, east, north = tiles.tile_bounds(1, 1, 1)
    assert west == pytest.approx(0.0)
    assert east == pytest.approx(180.0)
    assert south == pytest.approx(-85.051129, abs=1e-6)
    assert north == pytest.approx(0.0, abs=1e-6)


def test_zoom_and_tile_index_are_bounded():
    with pytest.raises(tiles.TileUnavailable):
        tiles.tile_bounds(tiles.MAX_ZOOM + 1, 0, 0)
    with pytest.raises(tiles.TileUnavailable):
        tiles.tile_bounds(2, 4, 0)


def test_nowcoast_tile_url_is_a_pinned_wms_getmap():
    stamp = datetime(2026, 12, 7, 23, 0, 5, tzinfo=UTC)
    url = tiles.nowcoast_tile_url("conus_base_reflectivity_mosaic", stamp, 5, 9, 12)
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert parts.hostname == tiles.NOWCOAST_HOST
    assert query["request"] == ["GetMap"]
    assert query["layers"] == ["conus_base_reflectivity_mosaic"]
    assert query["crs"] == ["CRS:84"]
    assert query["width"] == ["256"]
    assert query["height"] == ["256"]
    assert query["time"] == ["2026-12-07T23:00:05.000Z"]
    west, south, east, north = (float(value) for value in query["bbox"][0].split(","))
    assert west == pytest.approx(-78.75)
    assert east == pytest.approx(-67.5)
    assert south == pytest.approx(31.952162, abs=1e-5)
    assert north == pytest.approx(40.979898, abs=1e-5)


def test_iem_tile_url_substitutes_every_coordinate():
    template = (
        "https://mesonet.agron.iastate.edu/c/tile.py/1.0.0/"
        "ridge::USCOMP-N0Q-202612072255/{z}/{x}/{y}.png"
    )
    url = tiles.iem_tile_url(template, 6, 17, 24)
    assert url.endswith("/6/17/24.png")
    assert "{z}" not in url and "{x}" not in url and "{y}" not in url


def test_iem_template_requires_each_placeholder():
    with pytest.raises(tiles.TileUnavailable):
        tiles.iem_tile_url(
            "https://mesonet.agron.iastate.edu/tiles/{z}/{x}.png", 3, 1, 1
        )


def test_upstream_url_rejects_unlisted_providers():
    with pytest.raises(tiles.TileUnavailable):
        tiles.upstream_url(
            provider="example",
            product="layer",
            frame_url="https://example.com/{z}/{x}/{y}.png",
            frame_time=datetime.now(UTC),
            z=1,
            x=1,
            y=1,
        )


def test_download_rejects_an_unlisted_origin(monkeypatch):
    called = False

    def forbidden(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("fetch escaped the allowlist")

    monkeypatch.setattr(tiles, "_client", forbidden)
    with pytest.raises(tiles.TileUnavailable, match="origin_not_allowed"):
        tiles._download("https://example.com/tile.png", "agent", 1.0)
    assert not called


def test_cache_is_lru_bounded_and_expires(monkeypatch):
    cache = tiles.TileCache(2, 60)
    cache.put("a", tiles.CachedTile(b"a", "image/png", time.monotonic()))
    cache.put("b", tiles.CachedTile(b"b", "image/png", time.monotonic()))
    assert cache.get("a") is not None
    cache.put("c", tiles.CachedTile(b"c", "image/png", time.monotonic()))
    assert cache.get("b") is None
    assert len(cache) == 2

    cache.ttl_seconds = -1
    assert cache.get("a") is None
    assert cache.get("c") is None
    assert cache.size_bytes == 0


def test_cache_enforces_a_byte_budget_and_skips_oversized_tiles():
    cache = tiles.TileCache(10, 60, max_bytes=8)
    cache.put("a", tiles.CachedTile(b"aaaa", "image/png", time.monotonic()))
    cache.put("b", tiles.CachedTile(b"bbbb", "image/png", time.monotonic()))
    assert cache.size_bytes == 8 and len(cache) == 2
    cache.put("c", tiles.CachedTile(b"cccc", "image/png", time.monotonic()))
    assert cache.get("a") is None
    assert cache.size_bytes == 8 and len(cache) == 2
    cache.put("huge", tiles.CachedTile(b"x" * 9, "image/png", time.monotonic()))
    assert cache.get("huge") is None
    assert cache.size_bytes == 8


def test_tile_serves_a_cached_frame_without_another_fetch(monkeypatch):
    calls = []

    def fake_download(url, user_agent, timeout):
        calls.append(url)
        return tiles.CachedTile(b"png", "image/png", time.monotonic())

    monkeypatch.setattr(tiles, "_download", fake_download)
    kwargs = {
        "provider": "iem",
        "product": "n0q",
        "frame_url": "https://mesonet.agron.iastate.edu/t/{z}/{x}/{y}.png",
        "frame_time": datetime(2026, 12, 7, 23, 5, tzinfo=UTC),
        "z": 4,
        "x": 3,
        "y": 5,
        "user_agent": "NEXUS test agent",
        "timeout": 5.0,
    }
    key = tiles.cache_key("iem", "n0q", kwargs["frame_time"], 4, 3, 5)
    first = tiles.fetch_tile(key, **kwargs)
    second = tiles.fetch_tile(key, **kwargs)
    assert first.body == second.body
    assert len(calls) == 1
    assert tiles.cached(key) is first
