import json
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.config import Settings
from app.storm import atmosphere

BBOX = (-125.0, 24.0, -66.0, 50.0)
NOW = datetime(2026, 12, 8, 2, 15, tzinfo=UTC)


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("NEXUS_DB_PASSWORD", "local-test-credential-not-for-production")
    atmosphere.clear_caches()
    return Settings()


def _payload(bbox=BBOX, quality="balanced", *, hours=24):
    longitudes, latitudes = atmosphere.sample_lattice(bbox, quality)
    times = [
        (datetime(2026, 12, 8, 2, 0, tzinfo=UTC) + timedelta(hours=index)).strftime(
            "%Y-%m-%dT%H:00"
        )
        for index in range(hours)
    ]
    items = []
    values = {
        "temperature_2m": [8.0 + index * 0.1 for index in range(hours)],
        "relative_humidity_2m": [55.0] * hours,
        "precipitation": [0.0] * hours,
        "cloud_cover": [20.0] * hours,
        "pressure_msl": [1016.0] * hours,
        "surface_pressure": [1008.0] * hours,
        "wind_speed_10m": [5.0] * hours,
        "wind_direction_10m": [270.0] * hours,
        "wind_gusts_10m": [9.0] * hours,
    }
    for latitude in latitudes:
        for longitude in longitudes:
            items.append(
                {
                    "latitude": latitude,
                    "longitude": longitude,
                    "elevation": 30.0,
                    "hourly_units": {
                        "time": "iso8601",
                        **atmosphere.EXPECTED_UNITS,
                    },
                    "hourly": {"time": times, **values},
                }
            )
    return items


def test_layer_registry_has_core_and_secondary_products():
    registry = atmosphere.layer_registry(NOW)
    ids = {item.id for item in registry.items}
    assert {
        "wind",
        "temperature",
        "pressure_msl",
        "surface_pressure",
        "satellite_geocolor",
        "satellite_clean_ir",
        "satellite_visible",
        "precipitation",
        "cloud_cover",
        "humidity",
        "wind_gusts",
    } <= ids
    temperature = next(item for item in registry.items if item.id == "temperature")
    assert temperature.classification == "forecast"
    assert temperature.source_resolution_deg == pytest.approx(0.25)
    wind = next(item for item in registry.items if item.id == "wind")
    assert wind.variable == "wind_speed"
    precipitation = next(item for item in registry.items if item.id == "precipitation")
    assert precipitation.variable == "precipitation"
    assert precipitation.units == "mm"
    assert precipitation.legend.unit == "mm"
    visible = next(item for item in registry.items if item.id == "satellite_visible")
    assert visible.night_usable is False
    assert "daylight-only" in visible.caveat


def test_bbox_rejects_wrapping_span_and_invalid_coordinates():
    assert atmosphere.parse_bbox("-125,24,-66,50") == BBOX
    for value in (
        "170,0,-170,10",
        "-125,50,-66,24",
        "-200,0,10,10",
        "0,-90,10,10",
        "-125,24,-66,50,1",
        "-125,24,-66,150",
        "0,0,0.1,0.1",
    ):
        with pytest.raises(ValueError):
            atmosphere.parse_bbox(value)


def test_sample_lattice_is_bounded_and_row_major_south_to_north():
    longitudes, latitudes = atmosphere.sample_lattice(BBOX, "balanced")
    assert len(longitudes) == 11
    assert 6 <= len(latitudes) <= 11
    assert longitudes[0] == BBOX[0] and longitudes[-1] == BBOX[2]
    assert latitudes[0] == BBOX[1] and latitudes[-1] == BBOX[3]
    assert all(a < b for a, b in zip(longitudes, longitudes[1:], strict=False))
    assert all(a < b for a, b in zip(latitudes, latitudes[1:], strict=False))


def test_field_url_contains_every_coordinate_and_explicit_model_units():
    url = atmosphere.build_field_url(BBOX, "low", forecast_hours=24)
    assert url.startswith("https://api.open-meteo.com/v1/forecast?")
    assert "models=ecmwf_ifs025" in url
    assert "forecast_hours=24" in url
    assert "wind_speed_unit=ms" in url
    longitudes, latitudes = atmosphere.sample_lattice(BBOX, "low")
    assert url.count("latitude=") == 1
    assert url.count("longitude=") == 1
    assert len(longitudes) * len(latitudes) <= 49


def test_normalize_field_preserves_valid_times_units_and_missing_values():
    payload = _payload()
    payload[0]["hourly"]["temperature_2m"][0] = None
    field = atmosphere.normalize_field(payload, BBOX, "balanced", fetched_at=NOW)
    assert field.state == "ok"
    assert field.forecast_hours == 24
    assert field.samples[0].values["temperature"][0] is None
    assert field.samples[0].values["temperature"][1] == pytest.approx(8.1)
    assert field.samples[0].values["wind_direction"][0] == pytest.approx(270)
    assert field.valid_times[0] == datetime(2026, 12, 8, 2, 0, tzinfo=UTC)
    assert field.classification == "forecast"
    assert field.source_resolution_deg == pytest.approx(0.25)
    assert field.sample_count == field.nx * field.ny
    assert field.spacing_lon_deg > 0 and field.spacing_lat_deg > 0


def test_normalize_field_rejects_unexpected_units_and_misaligned_series():
    payload = _payload()
    payload[0]["hourly_units"]["wind_speed_10m"] = "km/h"
    with pytest.raises(atmosphere.AtmosphereUnavailable, match="unexpected_units"):
        atmosphere.normalize_field(payload, BBOX, "balanced")
    payload = _payload()
    payload[0]["hourly"]["cloud_cover"] = [1.0]
    with pytest.raises(atmosphere.AtmosphereUnavailable, match="unexpected_schema"):
        atmosphere.normalize_field(payload, BBOX, "balanced")


def test_field_cache_coalesces_refreshes_and_serves_stale_data_on_failure(settings):
    calls = {"count": 0}
    payload = json.dumps(_payload()).encode()

    def respond(request):
        calls["count"] += 1
        if calls["count"] > 1:
            return httpx.Response(503)
        return httpx.Response(
            200, content=payload, headers={"Content-Type": "application/json"}
        )

    transport = httpx.MockTransport(respond)
    with httpx.Client(transport=transport) as client:
        first = atmosphere.fetch_field(
            BBOX, "balanced", settings=settings, now=NOW, client=client
        )
        second = atmosphere.fetch_field(
            BBOX,
            "balanced",
            settings=settings,
            now=NOW + timedelta(seconds=30),
            client=client,
        )
        stale = atmosphere.fetch_field(
            BBOX,
            "balanced",
            settings=settings,
            now=NOW + timedelta(seconds=settings.storm_atmosphere_cache_seconds + 1),
            client=client,
        )
    assert calls["count"] == 2
    assert first.cached is False
    assert second.cached is True and second.state == "ok"
    assert stale.cached is True and stale.stale is True and stale.state == "degraded"
    assert stale.issues[0].code == "http_503"


def test_satellite_tile_url_uses_gibs_path_order_and_product_zoom_limit():
    definition = atmosphere.SATELLITE_DEFINITIONS[0]
    url = atmosphere.satellite_tile_url(
        definition, datetime(2026, 12, 8, 1, 30, tzinfo=UTC), 4, 6, 4
    )
    assert "/GOES-East_ABI_GeoColor/default/2026-12-08T01:30:00Z/" in url
    assert url.endswith("/GoogleMapsCompatible_Level7/4/4/6.png")
    with pytest.raises(atmosphere.AtmosphereUnavailable, match="invalid_zoom"):
        atmosphere.satellite_tile_url(
            definition, datetime(2026, 12, 8, 1, 30, tzinfo=UTC), 8, 0, 0
        )


def test_satellite_disk_cache_is_bounded_and_discards_expired_tiles(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(atmosphere, "SAT_DISK_CACHE_DIR", tmp_path)
    monkeypatch.setattr(atmosphere, "SAT_DISK_CACHE_MAX_BYTES", 10)
    monkeypatch.setattr(atmosphere, "SAT_DISK_CACHE_MAX_FILES", 2)
    atmosphere._satellite_disk_put("first", b"a" * 8)
    atmosphere._satellite_disk_put("second", b"b" * 8)
    files = list(tmp_path.glob("*.png"))
    assert len(files) <= 2
    assert sum(path.stat().st_size for path in files) <= 10
    assert all(len(path.stem) == 64 for path in files)

    monkeypatch.setattr(atmosphere, "SAT_CACHE_TTL_SECONDS", 1)
    path = atmosphere._satellite_disk_path("second")
    path.touch()
    old = path.stat().st_mtime - 5
    os.utime(path, (old, old))
    assert atmosphere._satellite_disk_get("second") is None
    assert not path.exists()
