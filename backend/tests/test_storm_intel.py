import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.storm import intel
from app.storm.api import (
    SavedLocationCreate,
    SavedLocationUpdate,
    _forecast_value,
    _intel_value,
    _slugify,
    _station_summary,
)
from app.storm.providers.base import ForecastPoint

FIXTURES = Path(__file__).parent / "fixtures" / "storm"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_bytes())


@pytest.fixture(autouse=True)
def clear_cache():
    intel.clear_caches()
    yield
    intel.clear_caches()


def test_geocode_parses_results_and_filters_invalid_entries(monkeypatch):
    payload = {
        "results": [
            {
                "id": 1,
                "name": "  Paris ",
                "admin1": "Ile-de-France",
                "country": "France",
                "country_code": "fr",
                "latitude": 48.85341,
                "longitude": 2.3488,
                "timezone": "Europe/Paris",
                "population": 2138551,
            },
            {"name": "", "latitude": 1, "longitude": 2},
            {"name": "Missing coordinates"},
            {
                "name": "Out of range",
                "latitude": 120,
                "longitude": 2,
            },
        ]
    }
    calls = []
    monkeypatch.setattr(
        intel, "_fetch_json", lambda *args, **kwargs: (calls.append(1) or payload, 100)
    )
    result = intel.geocode("  Paris  ", 6, user_agent="test", timeout=5)
    assert result.query == "Paris"
    assert result.cached is False
    assert len(result.items) == 1
    place = result.items[0]
    assert (place.name, place.admin1, place.country_code) == (
        "Paris",
        "Ile-de-France",
        "FR",
    )
    assert place.timezone == "Europe/Paris"
    assert place.latitude == pytest.approx(48.85341)

    cached = intel.geocode("paris", 6, user_agent="test", timeout=5)
    assert cached.cached is True
    assert cached.items[0].name == "Paris"
    assert len(calls) == 1


def test_geocode_rejects_short_queries_before_any_fetch(monkeypatch):
    monkeypatch.setattr(
        intel,
        "_fetch_json",
        lambda *args, **kwargs: pytest.fail("short query reached the provider"),
    )
    with pytest.raises(intel.IntelUnavailable, match="query_too_short"):
        intel.geocode("a", 5, user_agent="test", timeout=5)


def test_geocode_ignores_empty_result_lists(monkeypatch):
    monkeypatch.setattr(
        intel, "_fetch_json", lambda *args, **kwargs: ({"results": None}, 20)
    )
    result = intel.geocode("Atlantis", 5, user_agent="test", timeout=5)
    assert result.items == []
    assert result.cached is False


def test_fetch_rejects_unlisted_origins():
    with pytest.raises(intel.IntelUnavailable, match="origin_not_allowed"):
        intel._fetch_json(
            "https://example.test/lookalike",
            timeout=1,
            max_bytes=100,
            user_agent="test",
        )


def test_point_forecast_normalizes_timezone_units_and_sun_times(monkeypatch):
    payload = copy.deepcopy(load("open_meteo.json"))
    payload["timezone"] = "Europe/Paris"
    payload["timezone_abbreviation"] = "CET"
    payload["utc_offset_seconds"] = 3600
    payload["daily"]["sunrise"] = [f"{day}T07:30" for day in payload["daily"]["time"]]
    payload["daily"]["sunset"] = [f"{day}T17:10" for day in payload["daily"]["time"]]
    calls = []
    monkeypatch.setattr(
        intel,
        "_fetch_json",
        lambda *args, **kwargs: (calls.append(1) or payload, 4096),
    )
    point = intel.point_forecast(
        48.8566,
        2.3522,
        timezone="auto",
        model="best_match",
        user_agent="test",
        timeout=5,
    )
    assert point.cached is False
    assert point.timezone == "Europe/Paris"
    assert point.timezone_abbreviation == "CET"
    assert point.utc_offset_seconds == 3600
    assert point.metadata["requested_model"] == "best_match"
    assert point.daily[0].source_metadata["sunrise_local"] == "07:30"
    assert point.daily[0].source_metadata["sunset_local"] == "17:10"
    assert point.daily[0].valid_at == datetime(2026, 12, 6, 23, 0, tzinfo=UTC)
    assert point.hourly[0].valid_at == datetime(2026, 12, 7, 20, 0, tzinfo=UTC)
    assert point.hourly and point.daily

    again = intel.point_forecast(
        48.85664,
        2.35224,
        timezone="auto",
        model="best_match",
        user_agent="test",
        timeout=5,
    )
    assert again.cached is True
    assert len(calls) == 1


def test_point_forecast_rejects_invalid_timezone():
    with pytest.raises(intel.IntelUnavailable, match="invalid_timezone"):
        intel.point_forecast(
            0,
            0,
            timezone="../../etc/passwd",
            model="best_match",
            user_agent="test",
            timeout=1,
        )


def test_point_forecast_reports_provider_schema_failures(monkeypatch):
    payload = copy.deepcopy(load("open_meteo.json"))
    payload["hourly_units"]["temperature_2m"] = "°F"
    monkeypatch.setattr(intel, "_fetch_json", lambda *args, **kwargs: (payload, 100))
    with pytest.raises(intel.IntelUnavailable):
        intel.point_forecast(
            10,
            10,
            timezone="auto",
            model="best_match",
            user_agent="test",
            timeout=1,
        )


def test_slugify_produces_stable_identifier_slugs():
    assert _slugify("Washington, District of Columbia") == "washington-district-of"
    assert _slugify("  ") == "location"
    assert _slugify("9th Avenue") == "loc-9th-avenue"
    assert len(_slugify("A" * 80)) <= 32


def test_saved_location_input_trims_names_and_validates_coordinates():
    created = SavedLocationCreate(
        name="  Reykjavik   Harbor ",
        latitude=64.1466,
        longitude=-21.9426,
        timezone="Atlantic/Reykjavik",
    )
    assert created.name == "Reykjavik Harbor"
    with pytest.raises(ValidationError):
        SavedLocationCreate(name="   ", latitude=0, longitude=0)
    with pytest.raises(ValidationError):
        SavedLocationCreate(name="Bad", latitude=91, longitude=0)
    with pytest.raises(ValidationError):
        SavedLocationCreate(name="Bad", latitude=0, longitude=0, timezone="../etc")
    assert SavedLocationUpdate().name is None


class Row(dict):
    __getattr__ = dict.__getitem__


def test_station_summary_flags_stale_and_incomplete_observations():
    now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    row = {
        "id": 1,
        "provider": "nws",
        "station_identifier": "KDCA",
        "name": "Washington",
        "latitude": 38.85,
        "longitude": -77.03,
        "elevation_m": 4.0,
        "timezone": "America/New_York",
        "state": "VA",
        "county": "Arlington",
        "station_type": "ASOS",
        "aviation_icao": "KDCA",
    }
    observation = {
        "observed_at": now - timedelta(hours=2),
        "collected_at": now,
        "text_description": None,
        "temperature_c": 8.0,
        "dewpoint_c": None,
        "relative_humidity_pct": None,
        "wind_direction_deg": None,
        "wind_speed_kmh": None,
        "wind_gust_kmh": None,
        "barometric_pressure_hpa": None,
        "sea_level_pressure_hpa": None,
        "visibility_m": None,
        "wind_chill_c": None,
        "heat_index_c": None,
        "cloud_layers": [],
    }
    settings = SimpleNamespace(storm_observation_interval_seconds=600)
    summary = _station_summary(
        Row(**row), Row(**observation), now, settings, distance_km=3.2
    )
    assert summary.stale is True
    assert summary.incomplete is False
    assert summary.distance_km == 3.2
    assert summary.observation_age_seconds == 7200
    empty = _station_summary(row, None, now, settings)
    assert empty.incomplete is True
    assert empty.latest_observation is None


def test_forecast_values_expose_local_sun_times_from_metadata():
    now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    row = {
        "valid_at": now,
        "valid_to": now + timedelta(days=1),
        "is_daytime": None,
        "temperature_c": 9.0,
        "temperature_min_c": 3.0,
        "temperature_max_c": 11.0,
        "apparent_temperature_c": 7.0,
        "relative_humidity_pct": 60.0,
        "dewpoint_c": 2.0,
        "precipitation_mm": 0.0,
        "precipitation_probability_pct": 10.0,
        "wind_speed_kmh": 12.0,
        "wind_direction_deg": 180.0,
        "wind_gust_kmh": 20.0,
        "pressure_msl_hpa": 1015.0,
        "surface_pressure_hpa": 1010.0,
        "cloud_cover_pct": 40.0,
        "visibility_m": 20000.0,
        "weather_code": 1,
        "short_forecast": None,
        "source_metadata": {"sunrise_local": "07:12", "sunset_local": "16:48"},
    }
    value = _forecast_value(row)
    assert (value.sunrise_local, value.sunset_local) == ("07:12", "16:48")
    point = ForecastPoint(
        valid_at=now,
        temperature_c=9.0,
        source_metadata={"sunrise_local": "07:12"},
    )
    intel_value = _intel_value(point)
    assert intel_value.temperature_c == 9.0
    assert intel_value.sunrise_local == "07:12"
