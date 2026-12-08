import asyncio
import copy
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import sqlalchemy as sa
from pydantic import ValidationError

from app.collectors.base import CollectionError
from app.config import Settings
from app.storm.alerts import alert_display_priority, alert_kind
from app.storm.api import (
    AlertFilters,
    AlertSummary,
    Counts,
    ForecastFilters,
    ForecastResponse,
    ObservationFilters,
    RasterFilters,
    StationFilters,
    StormStatus,
    _alert_state,
    _alert_state_clause,
    _data_state,
    _issues,
    _provider_state,
    notice,
)
from app.storm.collector import _geometry_plan, _is_due
from app.storm.http import (
    SyncFetchError,
    cache_expiry,
    fetch,
    fetch_sync_bounded,
    retry_after_seconds,
)
from app.storm.models import StormAlert
from app.storm.providers import nws, open_meteo
from app.storm.providers.base import AlertRecord, StormDataError, ZoneRecord
from app.storm.providers.raster import iem_catalog, nowcoast_catalog
from app.storm.units import (
    compass_degrees,
    distance_m,
    parse_timestamp,
    parse_wind_text,
    percentage,
    pressure_hpa,
    speed_kmh,
    temperature_c,
    valid_geojson_geometry,
    valid_position,
)

FIXTURES = Path(__file__).parent / "fixtures" / "storm"
NOW = datetime(2026, 12, 7, 22, 0, tzinfo=UTC)


def load(name: str) -> object:
    return json.loads((FIXTURES / name).read_bytes())


def load_text(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("NEXUS_DB_PASSWORD", "local-test-credential-not-for-production")
    return Settings()


def health_row(**overrides) -> dict:
    return {
        "provider": "nws",
        "product": "alerts",
        "cooldown_until": None,
        "last_success_at": None,
        "last_error": None,
        "last_attempt_at": None,
        "consecutive_failures": 0,
    } | overrides


def utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def test_nws_grid_resolution_and_zone_identifiers():
    grid = nws.normalize_points(load("nws_points.json"))
    assert (grid.grid_id, grid.grid_x, grid.grid_y) == ("LWX", 96, 71)
    assert grid.forecast_hourly_url.endswith("/gridpoints/LWX/96,71/forecast/hourly")
    assert grid.forecast_zone == "DCZ001"
    assert grid.county_zone == "DCC001"
    assert grid.fire_weather_zone == "DCZ001"
    assert grid.radar_station == "KLWX"
    assert grid.relative_location == {"city": "Washington", "state": "DC"}


@pytest.mark.parametrize(
    "url",
    [
        "http://api.weather.gov/gridpoints/LWX/96,71/forecast",
        "https://api.weather.gov.evil.test/gridpoints/LWX/96,71/forecast",
        "https://user:secret@api.weather.gov/gridpoints/LWX/96,71/forecast",
        "https://api.weather.gov:8443/gridpoints/LWX/96,71/forecast",
        "",
    ],
)
def test_provider_supplied_urls_must_stay_on_the_nws_host(url):
    assert nws.safe_provider_url(url) is None


def test_grid_resolution_rejects_untrusted_links():
    payload = copy.deepcopy(load("nws_points.json"))
    payload["properties"]["forecastHourly"] = "https://example.test/forecast"
    with pytest.raises(StormDataError, match="invalid_grid_links"):
        nws.normalize_points(payload)


def test_nws_alerts_normalize_geometry_zones_and_cancellation():
    batch = nws.normalize_alerts(load("nws_alerts.json"), "DC,MD")
    assert batch.invalid_count == 0 and len(batch.records) == 2
    warning, cancelled = batch.records
    assert warning.event == "Winter Storm Warning"
    assert warning.severity == "Severe" and warning.urgency == "Expected"
    assert warning.zones == ["DCZ001", "MDC031"]
    assert warning.scope == "DC,MD"
    assert warning.geometry["type"] == "Polygon"
    assert warning.sent_at == utc("2026-12-08T01:55:00Z")
    assert warning.expires_at == utc("2026-12-08T11:00:00Z")
    assert cancelled.cancelled is True
    assert cancelled.geometry is None
    assert cancelled.instruction is None


def test_alert_invalid_rows_are_counted_without_discarding_valid_alerts():
    payload = copy.deepcopy(load("nws_alerts.json"))
    payload["features"][0]["properties"]["id"] = None
    payload["features"].append({"type": "Feature", "properties": None})
    batch = nws.normalize_alerts(payload, "DC")
    assert batch.invalid_count == 2
    assert [record.event for record in batch.records] == ["Coastal Flood Advisory"]


def test_out_of_range_alert_geometry_is_dropped_but_the_alert_is_kept():
    payload = copy.deepcopy(load("nws_alerts.json"))
    payload["features"][0]["geometry"]["coordinates"] = [[[0, 91], [1, 91], [1, 2]]]
    record = nws.normalize_alerts(payload, "DC").records[0]
    assert record.geometry is None
    assert record.event == "Winter Storm Warning"


def test_duplicate_alert_keeps_the_newer_report_and_a_cancellation_wins():
    payload = copy.deepcopy(load("nws_alerts.json"))
    newer = copy.deepcopy(payload["features"][0])
    newer["properties"]["sent"] = "2026-12-07T21:30:00-05:00"
    newer["properties"]["headline"] = "Updated winter storm warning"
    payload["features"].append(newer)
    warning = next(
        record
        for record in nws.normalize_alerts(payload, "DC,MD").records
        if record.event == "Winter Storm Warning"
    )
    assert warning.headline == "Updated winter storm warning"
    assert (
        len(
            [
                record
                for record in nws.normalize_alerts(payload, "DC,MD").records
                if record.event == "Winter Storm Warning"
            ]
        )
        == 1
    )
    older = copy.deepcopy(payload["features"][0])
    older["properties"]["sent"] = "2026-12-07T20:00:00-05:00"
    older["properties"]["headline"] = "Stale headline"
    payload["features"].append(older)
    warning = next(
        record
        for record in nws.normalize_alerts(payload, "DC,MD").records
        if record.event == "Winter Storm Warning"
    )
    assert warning.headline == "Updated winter storm warning"


def test_nws_observation_units_missing_values_and_position():
    record = nws.normalize_observation(load("nws_observation.json"), "KDCA")
    assert record.observed_at == utc("2026-12-07T21:52:00Z")
    assert record.temperature_c == pytest.approx(7.8)
    assert record.dewpoint_c is None
    assert record.relative_humidity_pct == pytest.approx(55)
    assert record.wind_direction_deg == pytest.approx(320)
    assert record.wind_speed_kmh == pytest.approx(11)
    assert record.barometric_pressure_hpa == pytest.approx(1018.2)
    assert record.sea_level_pressure_hpa == pytest.approx(1019.5)
    assert record.visibility_m == pytest.approx(16090)
    assert record.cloud_layers == [{"amount": "BKN", "base_m": 1460.0}]
    assert (record.latitude, record.longitude) == pytest.approx((38.8521, -77.0375))


def test_observation_converts_fahrenheit_and_rejects_naive_timestamps():
    payload = copy.deepcopy(load("nws_observation.json"))
    payload["properties"]["temperature"] = {
        "unitCode": "wmoUnit:degF",
        "value": 46.0,
    }
    assert nws.normalize_observation(payload, "KDCA").temperature_c == pytest.approx(
        7.777777, abs=1e-5
    )
    payload["properties"]["timestamp"] = "2026-12-07T21:52:00"
    with pytest.raises(StormDataError, match="invalid_observation_time"):
        nws.normalize_observation(payload, "KDCA")


def test_nws_station_metadata_and_coordinate_validation():
    record = nws.normalize_station(load("nws_station.json"))
    assert record.station_identifier == "KDCA"
    assert record.elevation_m == pytest.approx(4.6)
    assert record.county_zone == "VAC059"
    assert record.fire_weather_zone == "VAZ054"
    assert record.observation_url.endswith("/stations/KDCA/observations/latest")
    broken = copy.deepcopy(load("nws_station.json"))
    broken["geometry"]["coordinates"] = [-77.0, 91.0]
    with pytest.raises(StormDataError, match="invalid_station_position"):
        nws.normalize_station(broken)


def test_hourly_forecast_units_wind_ranges_and_issuance():
    batch = nws.normalize_forecast(
        load("nws_hourly.json"), product="hourly", model="NWS grid LWX 96,71"
    )
    series = batch.series
    assert batch.invalid_count == 0
    assert series.product == "hourly"
    assert series.issued_at == utc("2026-12-07T21:00:00Z")
    assert series.model == "NWS grid LWX 96,71"
    assert series.valid_from == utc("2026-12-07T22:00:00Z")
    first = series.points[0]
    assert first.temperature_c == pytest.approx(8.888889, abs=1e-5)
    assert first.wind_speed_kmh == pytest.approx(11.265408, abs=1e-5)
    assert first.wind_direction_deg == pytest.approx(315)
    assert first.precipitation_probability_pct == pytest.approx(10)
    assert first.source_metadata["wind_speed_range_kmh"] == pytest.approx([8.05, 14.48])
    assert series.points[2].wind_direction_deg is None


def test_daily_forecast_preserves_day_and_night_periods():
    series = nws.normalize_forecast(
        load("nws_daily.json"), product="daily", model="NWS grid LWX 96,71"
    ).series
    assert series.product == "daily"
    assert [point.is_daytime for point in series.points] == [True, False]
    assert series.points[0].valid_to == utc("2026-12-07T23:00:00Z")
    assert series.points[1].temperature_c == pytest.approx(1.666667, abs=1e-5)
    assert series.points[1].wind_speed_kmh == pytest.approx(8.04672)


def test_open_meteo_parses_hourly_and_daily_with_distinct_pressure_series():
    batch = open_meteo.normalize(load("open_meteo.json"))
    assert batch.invalid_count == 0
    assert len(batch.hourly.points) == 3
    assert len(batch.daily.points) == 2
    first = batch.hourly.points[0]
    assert first.valid_at == utc("2026-12-07T21:00:00Z")
    assert first.temperature_c == pytest.approx(7.8)
    assert first.apparent_temperature_c == pytest.approx(5.6)
    assert first.pressure_msl_hpa == pytest.approx(1019.5)
    assert first.surface_pressure_hpa == pytest.approx(1008.2)
    assert first.visibility_m == pytest.approx(16090)
    assert batch.hourly.points[1].visibility_m is None
    assert first.weather_code == 2
    day = batch.daily.points[0]
    assert day.temperature_max_c == pytest.approx(9.4)
    assert day.temperature_min_c == pytest.approx(1.2)
    assert day.precipitation_mm == pytest.approx(3.2)
    assert day.source_metadata["temperature_mean_c"] == pytest.approx(5.3)
    assert batch.hourly.model is None
    assert "did not identify" in batch.hourly.source_metadata["model_identification"]


def test_open_meteo_records_the_requested_model_without_claiming_an_echo():
    batch = open_meteo.normalize(load("open_meteo.json"), requested_model="best_match")
    assert batch.hourly.model is None
    assert batch.hourly.source_metadata["requested_model"] == "best_match"
    assert batch.hourly.source_metadata["model_echoed"] is False
    assert "best_match" in batch.hourly.source_metadata["model_identification"]


def test_open_meteo_rejects_unexpected_units_and_misaligned_series():
    payload = copy.deepcopy(load("open_meteo.json"))
    payload["hourly_units"]["temperature_2m"] = "°F"
    with pytest.raises(StormDataError, match="unexpected_units"):
        open_meteo.normalize(payload)
    payload = copy.deepcopy(load("open_meteo.json"))
    payload["hourly"]["wind_speed_10m"] = payload["hourly"]["wind_speed_10m"][:2]
    with pytest.raises(StormDataError, match="unexpected_schema"):
        open_meteo.normalize(payload)


def test_open_meteo_url_requests_explicit_units_and_utc():
    url = open_meteo.build_url(38.9072, -77.0369, model="best_match", forecast_days=7)
    assert url.startswith("https://api.open-meteo.com/v1/forecast?")
    assert "timezone=UTC" in url
    assert "wind_speed_unit=kmh" in url
    assert "temperature_unit=celsius" in url
    assert "pressure_msl" in url and "surface_pressure" in url
    assert "visibility" in url and "weather_code" in url


def test_nws_alerts_url_carries_each_configured_area():
    assert nws.alerts_url(["DC", "MD"]) == (
        "https://api.weather.gov/alerts/active?area=DC%2CMD"
    )


def test_nws_alerts_excludes_non_operational_messages():
    payload = copy.deepcopy(load("nws_alerts.json"))
    payload["features"][0]["properties"]["status"] = "Test"
    payload["features"][1]["properties"]["status"] = "Exercise"
    batch = nws.normalize_alerts(payload, "DC,MD")
    assert batch.records == []
    assert batch.invalid_count == 0
    assert batch.ignored_count == 2


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (32.0, "wmoUnit:degF", 0.0),
        (212.0, "wmoUnit:degF", 100.0),
        (0.0, "wmoUnit:degC", 0.0),
        (273.15, "wmoUnit:K", 0.0),
        (None, "wmoUnit:degC", None),
        (True, "wmoUnit:degC", None),
        (float("nan"), "wmoUnit:degC", None),
        (12.0, None, None),
    ],
)
def test_temperature_conversion_requires_a_known_unit(value, unit, expected):
    result = temperature_c(value, unit)
    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (10.0, "wmoUnit:km_h-1", 10.0),
        (10.0, "wmoUnit:m_s-1", 36.0),
        (10.0, "wmoUnit:kn", 18.52),
        (10.0, "wmoUnit:mi_h-1", 16.09344),
        (10.0, "wmoUnit:degC", None),
    ],
)
def test_speed_conversion(value, unit, expected):
    assert speed_kmh(value, unit) == (
        None if expected is None else pytest.approx(expected)
    )


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (1.0, "wmoUnit:km", 1000.0),
        (1.0, "wmoUnit:mi", 1609.344),
        (100.0, "wmoUnit:ft", 30.48),
        (5.0, "wmoUnit:m", 5.0),
        (5.0, "wmoUnit:degC", None),
    ],
)
def test_distance_conversion(value, unit, expected):
    assert distance_m(value, unit) == (
        None if expected is None else pytest.approx(expected)
    )


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (101820.0, "wmoUnit:Pa", 1018.2),
        (1013.2, "wmoUnit:hPa", 1013.2),
        (1013.2, "wmoUnit:mb", 1013.2),
        (1013.2, None, None),
    ],
)
def test_pressure_conversion_keeps_pascal_and_hectopascal_distinct(
    value, unit, expected
):
    assert pressure_hpa(value, unit) == (
        None if expected is None else pytest.approx(expected)
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5 to 9 mph", (8.04672, 14.484096, 11.265408)),
        ("10 mph", (16.09344, 16.09344, 16.09344)),
        ("3 m/s", (10.8, 10.8, 10.8)),
        ("calm", None),
        ("", None),
        (None, None),
    ],
)
def test_wind_text_parsing(text, expected):
    parsed = parse_wind_text(text)
    if expected is None:
        assert parsed is None
    else:
        assert parsed == pytest.approx(expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("NW", 315.0),
        ("N", 0.0),
        ("nne", 22.5),
        ("360", 0.0),
        ("CALM", None),
        ("", None),
        (None, None),
    ],
)
def test_compass_directions(text, expected):
    assert compass_degrees(text) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(55, 55.0), (0, 0.0), (100, 100.0), (101, None), (-1, None), (True, None)],
)
def test_percentage_bounds(value, expected):
    assert percentage(value) == expected


def test_timestamp_parsing_requires_an_offset_and_normalises_to_utc():
    assert parse_timestamp("2026-12-07T21:52:00Z") == utc("2026-12-07T21:52:00Z")
    assert parse_timestamp("2026-12-07T21:52:00+05:30") == utc("2026-12-07T16:22:00Z")
    assert parse_timestamp("2026-12-07T21:52:00") is None
    assert parse_timestamp("2026-12-07T21:52:00") is None
    assert parse_timestamp("not-a-time") is None
    assert parse_timestamp(None) is None


def test_coordinate_and_geojson_validation():
    assert valid_position(38.9072, -77.0369)
    assert not valid_position(91, 0)
    assert not valid_position(0, -181)
    assert not valid_position(float("nan"), 0)
    assert not valid_position(True, 0)
    polygon = {
        "type": "Polygon",
        "coordinates": [[[-77.1, 38.8], [-76.9, 38.8], [-76.9, 39.0], [-77.1, 38.8]]],
    }
    assert valid_geojson_geometry(polygon)
    multi = {"type": "MultiPolygon", "coordinates": [polygon["coordinates"]]}
    assert valid_geojson_geometry(multi)
    assert not valid_geojson_geometry({**polygon, "coordinates": [[[0, 91]]]})
    assert not valid_geojson_geometry({**polygon, "coordinates": []})
    assert not valid_geojson_geometry({"type": "Point", "coordinates": [0, 0]})
    assert not valid_geojson_geometry(None)


def test_forecast_hash_is_stable_and_separates_issuances():
    series = nws.normalize_forecast(
        load("nws_hourly.json"), product="hourly", model="NWS grid LWX 96,71"
    ).series
    identical = replace(series, points=list(series.points))
    assert series.content_hash() == identical.content_hash()
    reissued = replace(series, issued_at=series.issued_at + timedelta(hours=1))
    assert reissued.content_hash() != series.content_hash()
    changed = replace(
        series,
        points=[
            replace(series.points[0], temperature_c=99.0),
            *series.points[1:],
        ],
    )
    assert changed.content_hash() != series.content_hash()


def test_forecast_series_reports_its_valid_window():
    series = nws.normalize_forecast(
        load("nws_hourly.json"), product="hourly", model="NWS grid LWX 96,71"
    ).series
    assert series.valid_from == series.points[0].valid_at
    assert series.valid_to == series.points[-1].valid_to


def test_nowcoast_catalog_reads_wms_time_dimension_and_coverage():
    catalog = nowcoast_catalog(load_text("nowcoast_capabilities.xml"), frame_limit=2)
    assert len(catalog.products) == 1
    product = catalog.products[0]
    assert product.product == "conus_base_reflectivity_mosaic"
    assert product.crs == "CRS:84"
    assert product.temporal_support == "time_dimension"
    assert product.coverage_min_lon == pytest.approx(-129.99)
    assert product.coverage_max_lat == pytest.approx(55.0)
    assert len(catalog.frames) == 2
    assert catalog.frames[-1].frame_time == utc("2026-12-07T16:32:04Z")
    assert catalog.frames[-1].frame_time_source == "provider"
    assert "time=2026-12-07T16" in catalog.frames[-1].url
    assert "layers=conus_base_reflectivity_mosaic" in catalog.products[0].url_template


def test_nowcoast_rejects_unsafe_xml_and_missing_layers():
    with pytest.raises(StormDataError, match="unsafe_xml"):
        nowcoast_catalog(b"<!DOCTYPE x [<!ENTITY y 'z'>]><WMS_Capabilities/>")
    with pytest.raises(StormDataError, match="no_radar_layers"):
        nowcoast_catalog(b'<WMS_Capabilities xmlns="http://www.opengis.net/wms"/>')


def test_iem_catalog_uses_provider_valid_time_and_archive_layer():
    catalog = iem_catalog(json.dumps(load("iem_tms.json")).encode(), retrieved_at=NOW)
    assert {product.product for product in catalog.products} == {"n0q", "n0r"}
    assert len(catalog.frames) == 2
    frame = catalog.frames[0]
    assert frame.frame_time == utc("2026-12-07T16:30:00Z")
    assert frame.frame_time_source == "provider"
    assert frame.crs == "EPSG:3857"
    assert "ridge::USCOMP-N0Q-202612071630" in frame.url
    assert "/c/tile.py/1.0.0/" in frame.url
    assert "{z}/{x}/{y}.png" in frame.url
    assert catalog.products[0].temporal_support == "latest_with_archive"


def test_iem_catalog_rejects_missing_payload_fields():
    with pytest.raises(StormDataError, match="unexpected_schema"):
        iem_catalog(b"[]", retrieved_at=NOW)
    with pytest.raises(StormDataError, match="no_radar_layers"):
        iem_catalog(b'{"services": []}', retrieved_at=NOW)


def test_throttle_stops_retries_and_reports_retry_after():
    reservations: list[int] = []
    throttled: list[str | None] = []

    def respond(request):
        return httpx.Response(429, headers={"Retry-After": "120"})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await fetch(
                client,
                "https://api.weather.gov/alerts/active",
                timeout=1,
                attempts=3,
                headers={"User-Agent": "NEXUS-test"},
                before_attempt=lambda: reservations.append(1),
                on_throttled=throttled.append,
            )

    with pytest.raises(CollectionError, match="http_429"):
        asyncio.run(run())
    assert reservations == [1]
    assert throttled == ["120"]


def test_conditional_request_returns_not_modified_without_a_body():
    seen: dict[str, str | None] = {}

    def respond(request):
        seen["etag"] = request.headers.get("If-None-Match")
        return httpx.Response(304, headers={"ETag": '"abc123"'})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await fetch(
                client,
                "https://api.weather.gov/gridpoints/LWX/96,71/forecast",
                timeout=1,
                attempts=1,
                headers={"User-Agent": "NEXUS-test"},
                etag='"abc123"',
            )

    result = asyncio.run(run())
    assert result.not_modified is True
    assert result.payload == b""
    assert seen["etag"] == '"abc123"'


def test_transient_server_error_retries_then_succeeds():
    calls: list[int] = []
    sleeps: list[float] = []

    def respond(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(500)
        return httpx.Response(200, content=b'{"ok":true}')

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await fetch(
                client,
                "https://api.weather.gov/alerts/active",
                timeout=1,
                attempts=2,
                headers={"User-Agent": "NEXUS-test"},
                sleep=sleep,
            )

    result = asyncio.run(run())
    assert result.payload == b'{"ok":true}'
    assert len(calls) == 2 and len(sleeps) == 1


def test_long_retry_after_fails_without_a_second_attempt():
    calls: list[int] = []

    def respond(request):
        calls.append(1)
        return httpx.Response(503, headers={"Retry-After": "120"})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await fetch(
                client,
                "https://api.weather.gov/alerts/active",
                timeout=1,
                attempts=3,
                headers={"User-Agent": "NEXUS-test"},
            )

    with pytest.raises(CollectionError, match="http_503"):
        asyncio.run(run())
    assert len(calls) == 1


def test_sync_fetch_enforces_allowlist_headers_and_byte_limit():
    def respond(request):
        if request.url.path == "/big":
            return httpx.Response(
                200,
                content=b"x" * 17,
                headers={"Content-Type": "application/json"},
            )
        return httpx.Response(
            200,
            content=b'{"ok":true}',
            headers={"Content-Type": "application/json"},
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = fetch_sync_bounded(
            client,
            "https://api.weather.gov/test",
            timeout=5,
            headers={"Accept": "application/json"},
            max_bytes=64,
            allowed_hosts=frozenset({"api.weather.gov"}),
            expected_content_type="application/json",
        )
        assert result.body == b'{"ok":true}'
        assert result.duration_ms >= 0
        with pytest.raises(SyncFetchError, match="payload_too_large"):
            fetch_sync_bounded(
                client,
                "https://api.weather.gov/big",
                timeout=5,
                headers={},
                max_bytes=16,
                allowed_hosts=frozenset({"api.weather.gov"}),
            )
        with pytest.raises(SyncFetchError, match="origin_not_allowed"):
            fetch_sync_bounded(
                client,
                "https://example.test/test",
                timeout=5,
                headers={},
                max_bytes=64,
                allowed_hosts=frozenset({"api.weather.gov"}),
            )


def test_cache_expiry_respects_provider_headers_and_our_cadence():
    now = datetime(2026, 12, 7, 16, 0, tzinfo=UTC)
    assert cache_expiry(
        {"cache-control": "public, max-age=600"}, now, max_seconds=180
    ) == now + timedelta(seconds=180)
    assert cache_expiry({"cache-control": "no-store"}, now) is None
    assert cache_expiry({"cache-control": "public, max-age=0"}, now) == now
    assert cache_expiry(
        {"expires": "Mon, 07 Dec 2026 16:10:00 GMT"}, now, max_seconds=3600
    ) == now + timedelta(minutes=10)
    assert cache_expiry({}, now) is None
    assert retry_after_seconds("120", now) == 120
    assert retry_after_seconds("Mon, 07 Dec 2026 16:01:00 GMT", now) == 60
    assert retry_after_seconds("invalid", now) is None


def test_provider_state_distinguishes_failure_from_legitimate_empty_data(settings):
    now = NOW
    assert _provider_state(health_row(), now, settings) == "never"
    assert (
        _provider_state(health_row(last_error="http_503"), now, settings) == "failing"
    )
    fresh = health_row(last_success_at=now - timedelta(seconds=30))
    assert _provider_state(fresh, now, settings) == "fresh"
    stale = health_row(last_success_at=now - timedelta(hours=3))
    assert _provider_state(stale, now, settings) == "stale"
    cooling = health_row(cooldown_until=now + timedelta(minutes=5))
    assert _provider_state(cooling, now, settings) == "cooldown"
    issues = _issues([health_row(last_error="http_403")], now, settings)
    assert [issue.code for issue in issues] == ["provider_error"]
    assert _issues([fresh], now, settings) == []


def test_data_state_never_presents_a_provider_outage_as_empty_success(settings):
    now = NOW
    failing = [health_row(last_error="timeout", last_attempt_at=now)]
    issues = _issues(failing, now, settings)
    assert _data_state(failing, issues, 0) == "unavailable"
    assert _data_state([], [], 0) == "unavailable"
    assert _data_state([], [], 4) == "degraded"
    healthy = [health_row(last_success_at=now)]
    assert _data_state(healthy, _issues(healthy, now, settings), 4) == "ok"
    assert _data_state(healthy, _issues(healthy, now, settings), 0) == "ok"


def test_alert_state_reports_cancellation_withdrawal_and_expiry():
    base = {
        "cancelled_at": None,
        "withdrawn_at": None,
        "expires_at": None,
        "ends_at": None,
        "onset_at": None,
    }
    assert _alert_state(base, NOW) == "active"
    assert _alert_state({**base, "onset_at": NOW + timedelta(hours=1)}, NOW) == (
        "scheduled"
    )
    assert _alert_state({**base, "expires_at": NOW - timedelta(minutes=1)}, NOW) == (
        "expired"
    )
    assert _alert_state({**base, "withdrawn_at": NOW}, NOW) == "withdrawn"
    assert _alert_state({**base, "cancelled_at": NOW}, NOW) == "cancelled"


def test_lifecycle_clause_preserves_alerts_with_missing_expiry_bounds():
    engine = sa.create_engine("sqlite://")
    with engine.connect() as connection:
        connection.execute(sa.text("ATTACH DATABASE ':memory:' AS nexus"))
        connection.execute(
            sa.text(
                "CREATE TABLE nexus.storm_alerts (id INTEGER, cancelled_at DATETIME, "
                "withdrawn_at DATETIME, expires_at DATETIME, ends_at DATETIME, "
                "onset_at DATETIME)"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO nexus.storm_alerts VALUES "
                "(1, NULL, NULL, NULL, NULL, NULL), "
                "(2, NULL, NULL, NULL, '2026-12-09 00:00:00', NULL), "
                "(3, NULL, NULL, '2026-12-09 00:00:00', NULL, NULL), "
                "(4, NULL, NULL, '2026-12-06 00:00:00', NULL, NULL), "
                "(5, NULL, NULL, NULL, '2026-12-06 00:00:00', NULL), "
                "(6, '2026-12-06 00:00:00', NULL, NULL, NULL, NULL)"
            )
        )
        statement = (
            sa.select(sa.literal_column("id"))
            .select_from(StormAlert.__table__)
            .where(_alert_state_clause("active", NOW))
            .order_by(sa.literal_column("id"))
        )
        assert [row[0] for row in connection.execute(statement)] == [1, 2, 3]


def test_alert_filters_accept_region_and_kind_but_reject_unknown_fields():
    filters = AlertFilters(region="ga", kind="warning", active=False)
    assert filters.region == "ga" and not filters.active
    with pytest.raises(ValidationError):
        AlertFilters(region="Georgia")
    with pytest.raises(ValidationError):
        AlertFilters(unknown="value")


def test_storm_schedule_is_due_only_after_its_interval():
    row = SimpleNamespace(last_attempt_at=NOW - timedelta(seconds=599))
    assert _is_due(row, NOW, 600, force=False) is False
    assert _is_due(row, NOW, 300, force=False) is True
    assert _is_due(row, NOW, 3600, force=True) is True
    assert _is_due(SimpleNamespace(last_attempt_at=None), NOW, 600, force=False)


def test_storm_settings_defaults_and_validation(settings):
    assert settings.storm_enabled is True
    assert settings.storm_alert_interval_seconds == 180
    assert settings.storm_observation_interval_seconds == 600
    assert settings.storm_forecast_interval_seconds == 1800
    assert settings.storm_raster_interval_seconds == 300
    assert settings.storm_stations == ["KDCA", "KIAD", "KBWI", "KATL"]
    assert settings.storm_alert_areas == ["DC", "MD", "VA", "GA"]
    assert settings.storm_zone_fetch_limit == 24
    assert len(settings.storm_locations) == 4
    assert settings.storm_locations[0].slug == "washington-dc"
    assert settings.storm_open_meteo_model == "best_match"
    assert settings.storm_user_agent.startswith("NEXUS-Intelligence/0.1")
    with pytest.raises(ValidationError, match="Storm station identifiers"):
        Settings(storm_stations=["KDCA", "KDCA"])
    with pytest.raises(ValidationError, match="Storm alert areas"):
        Settings(storm_alert_areas=["DC", "dc"])
    with pytest.raises(ValidationError, match="Storm User-Agent"):
        Settings(storm_user_agent="curl/8.0 (untrusted)")
    with pytest.raises(ValidationError, match="storm_alert_interval_seconds"):
        Settings(storm_alert_interval_seconds=10)
    with pytest.raises(ValidationError, match="storm_zone_fetch_limit"):
        Settings(storm_zone_fetch_limit=101)
    with pytest.raises(ValidationError, match="storm_locations"):
        Settings(
            storm_locations=[
                {
                    "slug": "washington-dc",
                    "name": "One",
                    "latitude": 38.9,
                    "longitude": -77.0,
                },
                {
                    "slug": "washington-dc",
                    "name": "Two",
                    "latitude": 38.8,
                    "longitude": -77.1,
                },
            ]
        )
    with pytest.raises(ValidationError, match="latitude"):
        Settings(
            storm_locations=[
                {
                    "slug": "invalid",
                    "name": "Invalid",
                    "latitude": 95,
                    "longitude": -77.0,
                }
            ]
        )


@pytest.mark.parametrize(
    ("model", "values"),
    [
        (StationFilters, {"bbox": "0,20,10,10"}),
        (StationFilters, {"limit": 501}),
        (ObservationFilters, {"hours": 169}),
        (ObservationFilters, {"limit": 0}),
        (ForecastFilters, {"location": "Not A Slug"}),
        (ForecastFilters, {"location": "washington-dc", "provider": "acme"}),
        (ForecastFilters, {"location": "washington-dc", "hours": 169}),
        (AlertFilters, {"bbox": "-10,0,-20,0"}),
        (AlertFilters, {"area": "!"}),
        (AlertFilters, {"limit": 501}),
        (RasterFilters, {"hours": 49}),
        (RasterFilters, {"provider": "acme"}),
    ],
)
def test_storm_api_rejects_invalid_filters_and_unbounded_responses(model, values):
    with pytest.raises(ValidationError):
        model.model_validate(values)


def test_storm_status_response_contract():
    status = StormStatus(
        generated_at=NOW,
        state="ok",
        partial=False,
        counts=Counts(
            stations=1,
            observations=2,
            locations=1,
            forecast_runs=1,
            forecast_values=3,
            alerts_total=1,
            alerts_active=1,
            raster_products=2,
            raster_frames=4,
        ),
        providers=[],
        latest={"observation": NOW},
        issues=[],
        attribution=[],
    )
    assert status.counts.forecast_values == 3
    alert = AlertSummary(
        id=1,
        provider="nws",
        provider_alert_id="urn:oid:1",
        event="Winter Storm Warning",
        headline=None,
        area_desc=None,
        severity="Severe",
        certainty="Likely",
        urgency="Expected",
        status="Actual",
        message_type="Alert",
        category="Met",
        state="active",
        sent_at=NOW,
        effective_at=None,
        onset_at=None,
        expires_at=None,
        ends_at=None,
        cancelled_at=None,
        withdrawn_at=None,
        first_seen_at=NOW,
        last_seen_at=NOW,
        zones=["DCZ001"],
        geometry_available=False,
    )
    assert alert.state == "active"


def test_forecast_response_contract_reports_partial_data():
    response = ForecastResponse(
        generated_at=NOW,
        state="degraded",
        location="washington-dc",
        provider="nws",
        product="hourly",
        run=None,
        values=[],
        available_providers=["open_meteo"],
        source=notice("nws"),
        partial=True,
        issues=[],
    )
    assert response.state == "degraded" and response.run is None


def _alert(**overrides) -> AlertRecord:
    values = {
        "provider": "nws",
        "provider_alert_id": "alert-1",
        "event": "Winter Storm Warning",
        "scope": "DC",
        "severity": "Severe",
        "message_type": "Alert",
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [[-77.1, 38.8], [-76.9, 38.8], [-76.9, 39.0], [-77.1, 38.8]]
            ],
        },
    }
    values.update(overrides)
    return AlertRecord(**values)


def test_alert_zone_refs_prefer_official_urls_and_keep_provenance():
    refs = nws.alert_zone_refs(
        {
            "affectedZones": [
                "https://api.weather.gov/zones/forecast/DCZ001",
                "https://api.weather.gov/zones/county/MDC031",
            ],
            "geocode": {"UGC": ["DCZ001", "MDC031"]},
        }
    )
    assert refs == [
        {
            "type": "forecast",
            "id": "DCZ001",
            "url": "https://api.weather.gov/zones/forecast/DCZ001",
        },
        {
            "type": "county",
            "id": "MDC031",
            "url": "https://api.weather.gov/zones/county/MDC031",
        },
    ]
    assert (
        nws.alert_zone_refs({"geocode": {"UGC": ["MDC003", "011001"]}})[0]["type"]
        == "county"
    )
    assert (
        nws.alert_zone_refs({"affectedZones": ["https://example.test/zones/x"]}) == []
    )


def test_nws_zone_normalization_accepts_only_valid_official_geometry():
    zone = nws.normalize_zone(
        load("nws_zone.json"), zone_type="county", zone_id="DC001"
    )
    assert zone.name == "District of Columbia" and zone.state == "DC"
    assert zone.source_url == "https://api.weather.gov/zones/county/DC001"
    assert zone.geometry["type"] == "Polygon"
    invalid = copy.deepcopy(load("nws_zone.json"))
    invalid["geometry"]["coordinates"][0][0] = [-77.1, 91]
    with pytest.raises(StormDataError, match="invalid_zone_geometry"):
        nws.normalize_zone(invalid, zone_type="county", zone_id="DC001")


def test_alert_priority_is_display_only_and_warning_family_is_ordered():
    severe_warning = _alert()
    severe_watch = _alert(event="Winter Storm Watch")
    moderate_advisory = _alert(event="Coastal Flood Advisory", severity="Moderate")
    assert alert_kind(severe_warning.event) == "warning"
    assert alert_kind(severe_watch.event) == "watch"
    assert alert_kind(moderate_advisory.event) == "advisory"
    assert alert_display_priority(severe_warning) > alert_display_priority(severe_watch)
    assert alert_display_priority(severe_watch) > alert_display_priority(
        moderate_advisory
    )


def test_alert_content_hash_tracks_official_updates_and_is_stable():
    alert = _alert()
    assert alert.content_hash() == _alert().content_hash()
    update = _alert(
        message_type="Update",
        references=[{"identifier": "urn:oid:previous", "sent": "2026-12-07T21:00:00Z"}],
    )
    assert update.content_hash() != alert.content_hash()
    assert update.snapshot()["references"][0]["identifier"] == "urn:oid:previous"


def test_alert_geometry_plan_distinguishes_direct_zone_and_partial_geometry():
    direct = _alert()
    assert _geometry_plan(direct, {}) == ("polygon", "direct", [], [])

    zone = _alert(
        geometry=None,
        zone_refs=[
            {"type": "county", "id": "MDC031"},
            {"type": "forecast", "id": "DCZ001"},
        ],
    )
    cached = {
        ("county", "MDC031"): ZoneRecord(
            provider="nws",
            zone_id="MDC031",
            zone_type="county",
            name="Montgomery",
            state="MD",
            geometry={"type": "Polygon", "coordinates": []},
            source_url="https://api.weather.gov/zones/county/MDC031",
        )
    }
    assert _geometry_plan(zone, cached) == (
        "zone",
        "zone_partial",
        ["county:MDC031", "forecast:DCZ001"],
        ["county:MDC031"],
    )
    cached[("forecast", "DCZ001")] = replace(
        cached[("county", "MDC031")],
        zone_id="DCZ001",
        zone_type="forecast",
        name="District of Columbia",
        state="DC",
        source_url="https://api.weather.gov/zones/forecast/DCZ001",
    )
    assert _geometry_plan(zone, cached)[1] == "zone_derived"
    assert _geometry_plan(zone, {}) == (
        None,
        "none",
        ["county:MDC031", "forecast:DCZ001"],
        [],
    )
