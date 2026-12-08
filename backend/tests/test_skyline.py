import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from app.collectors.adsb_lol import AdsbLolAdapter
from app.collectors.base import CollectionError, download_json
from app.collectors.skyline import cooldown_for, snapshot_counts
from app.config import Settings
from app.skyline import (
    Filters,
    HistoryFilters,
    MapFilters,
    PageFilters,
    TrailFilters,
)
from app.skyline_config import DEFAULT_REGIONS

ADAPTER = AdsbLolAdapter(DEFAULT_REGIONS[0], 600)


@pytest.fixture
def recording():
    return json.loads((Path(__file__).parent / "fixtures/adsb_lol.json").read_text())


def test_recorded_response_geo_order_units_and_surface_status(recording):
    batch = ADAPTER.normalize(recording)
    airborne, ground = batch.records
    assert ADAPTER.url == "https://api.adsb.lol/v2/point/38.9072/-77.0369/45"
    assert batch.generated_at == datetime.fromtimestamp(recording["now"] / 1000, UTC)
    assert (airborne.longitude, airborne.latitude) == (-77.84, 39.24)
    assert airborne.observed_at == datetime.fromtimestamp(1796604057, UTC)
    assert ground.observed_at == datetime.fromtimestamp(1796604056, UTC)
    assert (airborne.identifier, airborne.callsign, airborne.aircraft_type) == (
        "a00001",
        "TEST1",
        "E55P",
    )
    assert airborne.barometric_altitude_m == pytest.approx(1798.32)
    assert airborne.geometric_altitude_m == pytest.approx(1775.46)
    assert airborne.ground_speed_mps == pytest.approx(131.6978)
    assert airborne.ground_track_deg == pytest.approx(89.33)
    assert airborne.vertical_rate_mps == pytest.approx(-3.5763)
    assert airborne.vertical_rate_source == "barometric"
    assert airborne.on_ground is False
    assert ground.on_ground is True and ground.barometric_altitude_m is None
    assert ground.ground_track_deg is ground.vertical_rate_mps is None


def test_missing_measurements_stay_unknown_and_non_icao_addresses_are_distinct(
    recording,
):
    recording["ac"][0] = {
        "hex": "~A00001",
        "lat": 0,
        "lon": 0,
        "seen_pos": 0,
        "geom_rate": 120,
        "gs": 0,
    }
    observation = ADAPTER.normalize(recording).records[0]
    assert observation.identifier == "~a00001"
    assert observation.on_ground is None and observation.barometric_altitude_m is None
    assert observation.callsign is None and observation.aircraft_type is None
    assert observation.vertical_rate_mps == pytest.approx(0.6096)
    assert observation.vertical_rate_source == "geometric"
    assert observation.ground_speed_mps == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("lat", 91),
        ("lon", -181),
        ("lat", True),
        ("lon", float("nan")),
        ("seen_pos", None),
        ("seen_pos", 121),
        ("hex", "not-icao"),
    ],
)
def test_invalid_rows_do_not_discard_the_rest_of_the_region(recording, field, value):
    recording["ac"][0][field] = value
    batch = ADAPTER.normalize(recording)
    assert len(batch.records) == batch.invalid_count == 1
    assert batch.records[0].identifier == "a00002"


def test_malformed_snapshot_and_snapshot_without_usable_positions(recording):
    recording["ac"] = [{"hex": "a00001", "seen": 0}]
    with pytest.raises(CollectionError, match="invalid_adsb_response"):
        ADAPTER.normalize(recording)
    recording["total"] = 1
    with pytest.raises(CollectionError, match="no_usable_positions"):
        ADAPTER.normalize(recording)
    recording.update(ac=[], total=0)
    assert ADAPTER.normalize(recording).records == []


def test_duplicate_aircraft_uses_newest_position(recording):
    earlier = {**recording["ac"][0], "seen_pos": 40, "lat": 38.9}
    recording["ac"].insert(0, earlier)
    recording["total"] += 1
    assert len(snapshot := ADAPTER.normalize(recording).records) == 2
    assert snapshot[0].latitude == 39.24


def test_snapshot_counts_classify_observed_aircraft():
    records = [
        SimpleNamespace(on_ground=False),
        SimpleNamespace(on_ground=False),
        SimpleNamespace(on_ground=True),
        SimpleNamespace(on_ground=None),
    ]
    assert snapshot_counts(records) == {
        "total": 4,
        "airborne": 2,
        "on_ground": 1,
        "ground_status_unknown": 1,
    }


def test_provider_cooldown_accepts_seconds_and_dates():
    now = datetime(2026, 12, 6, 23, tzinfo=UTC)
    assert cooldown_for("120", now) == now + timedelta(minutes=2)
    assert cooldown_for("Mon, 07 Dec 2026 00:10:00 GMT", now) == now + timedelta(
        minutes=70
    )
    for invalid in ("", "invalid", None):
        assert cooldown_for(invalid, now) == now + timedelta(hours=1)


def test_throttle_halts_retries_and_counts_only_actual_attempts():
    reserved = []
    blocked = []

    def respond(request):
        assert request.headers["x-api-key"] == "example-key"
        return httpx.Response(429, headers={"Retry-After": "120"})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await download_json(
                client,
                ADAPTER.url,
                1,
                3,
                before_attempt=lambda: reserved.append(1),
                on_throttled=blocked.append,
                headers={"x-api-key": "example-key"},
            )

    with pytest.raises(CollectionError, match="http_429"):
        asyncio.run(run())
    assert reserved == [1] and blocked == ["120"]


def test_source_configuration_limits_and_password_requirements(monkeypatch):
    monkeypatch.setenv("NEXUS_DB_PASSWORD", "local-test-credential-not-for-production")
    settings = Settings()
    assert not settings.skyline_enabled
    assert (
        settings.skyline_interval_seconds,
        settings.skyline_daily_budget,
        settings.skyline_retention_days,
    ) == (600, 350, 7)
    assert len(settings.skyline_regions) == 2
    with pytest.raises(ValidationError, match="skyline_regions"):
        Settings(skyline_regions=[DEFAULT_REGIONS[0], DEFAULT_REGIONS[0]])
    with pytest.raises(ValidationError, match="skyline_daily_budget"):
        Settings(skyline_daily_budget=451)
    with pytest.raises(ValidationError, match="skyline_api_key"):
        Settings(skyline_api_key="invalid\nheader")


@pytest.mark.parametrize(
    ("model", "values"),
    [
        (Filters, {"bbox": "0,20,10,10"}),
        (Filters, {"min_altitude_m": 1500, "max_altitude_m": 1000}),
        (Filters, {"min_speed_mps": 20, "max_speed_mps": 10}),
        (PageFilters, {"limit": 201}),
        (MapFilters, {"limit": 1001}),
        (TrailFilters, {"hours": 169}),
        (HistoryFilters, {"hours": 169}),
        (HistoryFilters, {"limit": 9}),
    ],
)
def test_api_rejects_invalid_filters_and_unbounded_responses(model, values):
    with pytest.raises(ValidationError):
        model.model_validate(values)
