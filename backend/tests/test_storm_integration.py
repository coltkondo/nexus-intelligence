from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.storm.contracts import (
    Coverage,
    DataSourceHealth,
    HistoricalWeatherQuery,
    TimestampedMapLayer,
    WeatherAlertLifecycleEvent,
)
from app.storm.integration import (
    _counts,
    _distribution,
    _histogram,
    _percentile,
    _state,
)


def test_percentile_interpolates_and_handles_empty_samples():
    assert _percentile([], 0.5) is None
    assert _percentile([4.0], 0.9) == 4.0
    assert _percentile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5
    assert _percentile([1.0, 2.0, 3.0, 4.0], 0.1) == 1.3
    assert _percentile([1.0, 2.0, 3.0, 4.0], 0.9) == 3.7


def test_histogram_counts_every_value_once_and_bounds_the_final_bin():
    bins = _histogram([0.0, 1.9, 2.0, 4.0], 2.0, "°C")
    assert [bin.model_dump() for bin in bins] == [
        {"label": "0–2 °C", "count": 2},
        {"label": "2–4 °C", "count": 2},
    ]
    assert _histogram([], 2.0, "°C") == []


def test_distribution_reports_sample_count_percentiles_and_spread():
    distribution = _distribution([10.0, 12.0, 14.0], "°C", 2.0)
    assert distribution is not None
    assert distribution.sample_count == 3
    assert distribution.minimum == 10.0
    assert distribution.maximum == 14.0
    assert distribution.mean == 12.0
    assert distribution.p50 == 12.0
    assert distribution.p10 == 10.4
    assert _distribution([], "°C", 2.0) is None


def test_counts_are_deterministic_and_sorted_by_frequency():
    counts = _counts(["Warning", "Watch", "Warning", "Advisory", "Warning"])
    assert [item.model_dump() for item in counts] == [
        {"label": "Warning", "count": 3},
        {"label": "Advisory", "count": 1},
        {"label": "Watch", "count": 1},
    ]


def test_state_distinguishes_complete_partial_and_missing_coverage():
    assert _state([True, True]) == "ok"
    assert _state([True, False]) == "degraded"
    assert _state([False, False]) == "unavailable"


def test_historical_weather_query_bounds_samples_and_variables():
    query = HistoricalWeatherQuery(
        bbox=(-125.0, 24.0, -66.0, 50.0),
        start=datetime(2026, 12, 7, tzinfo=UTC),
        end=datetime(2026, 12, 8, tzinfo=UTC),
        variables=["temperature"],
    )
    assert query.max_samples == 5000
    with pytest.raises(ValidationError):
        HistoricalWeatherQuery(
            bbox=(-125.0, 24.0, -66.0),
            start=datetime(2026, 12, 7, tzinfo=UTC),
            end=datetime(2026, 12, 8, tzinfo=UTC),
            variables=["temperature"],
        )
    with pytest.raises(ValidationError):
        HistoricalWeatherQuery(
            bbox=(-125.0, 24.0, -66.0, 50.0),
            start=datetime(2026, 12, 7, tzinfo=UTC),
            end=datetime(2026, 12, 8, tzinfo=UTC),
            variables=[],
        )
    with pytest.raises(ValidationError):
        HistoricalWeatherQuery(
            bbox=(-125.0, 24.0, -66.0, 50.0),
            start=datetime(2026, 12, 7, tzinfo=UTC),
            end=datetime(2026, 12, 8, tzinfo=UTC),
            variables=["temperature"],
            max_samples=0,
        )


def test_alert_lifecycle_and_source_health_reject_unknown_states():
    event = WeatherAlertLifecycleEvent(
        alert_id=1,
        provider="nws",
        provider_alert_id="urn:oid:1",
        event="Winter Storm Warning",
        lifecycle="updated",
        occurred_at=datetime(2026, 12, 8, tzinfo=UTC),
    )
    assert event.lifecycle == "updated"
    with pytest.raises(ValidationError):
        WeatherAlertLifecycleEvent(
            alert_id=1,
            provider="nws",
            provider_alert_id="urn:oid:1",
            event="Warning",
            lifecycle="acknowledged",
            occurred_at=datetime(2026, 12, 8, tzinfo=UTC),
        )
    assert (
        DataSourceHealth(
            module="storm",
            provider="nws",
            product="alerts",
            state="fresh",
        ).state
        == "fresh"
    )
    with pytest.raises(ValidationError):
        DataSourceHealth(
            module="storm",
            provider="nws",
            product="alerts",
            state="healthy",
        )


def test_timestamped_layer_keeps_observation_and_forecast_times_separate():
    layer = TimestampedMapLayer(
        id="radar",
        module="storm",
        label="Base reflectivity",
        kind="raster",
        provider="nowcoast",
        product="conus_base_reflectivity_mosaic",
        classification="observation",
        observed_at=datetime(2026, 12, 8, 15, 15, tzinfo=UTC),
        generated_at=datetime(2026, 12, 8, 15, 20, tzinfo=UTC),
        coverage=Coverage(west=-126, south=24, east=-66, north=50),
    )
    assert layer.valid_at is None
    assert layer.issued_at is None
    assert layer.observed_at != layer.generated_at
