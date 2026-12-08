"""Reusable cross-module contracts for NEXUS weather intelligence.

These models describe data that STORM can expose to future modules such as
WATCHTOWER and ARCHIVE. They are deliberately transport-only: nothing here
creates a broker, a queue or a second ingestion path.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Module = Literal["storm", "skyline", "atlas", "overview"]
ContractState = Literal["ok", "degraded", "unavailable"]
GeometryQuality = Literal["direct", "zone_derived", "zone_partial", "none"]


class Coverage(BaseModel):
    west: float
    south: float
    east: float
    north: float


class NormalizedGeoEvent(BaseModel):
    """A module-neutral geospatial event with explicit provenance."""

    event_id: str
    module: Module
    kind: str
    title: str
    latitude: float | None = None
    longitude: float | None = None
    geometry: dict | None = None
    geometry_quality: GeometryQuality | None = None
    severity: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    observed_at: datetime | None = None
    source: str
    source_url: str | None = None
    attribution: str | None = None
    attributes: dict = Field(default_factory=dict)


class WeatherAlertLifecycleEvent(BaseModel):
    """An official alert transition, preserving provider identity and text."""

    alert_id: int
    provider: str
    provider_alert_id: str
    event: str
    lifecycle: Literal[
        "issued", "updated", "cancelled", "withdrawn", "expired", "scheduled"
    ]
    occurred_at: datetime
    severity: str | None = None
    headline: str | None = None
    source_url: str | None = None
    geometry_quality: GeometryQuality | None = None


class DataSourceHealth(BaseModel):
    module: Module
    provider: str
    product: str
    state: Literal["fresh", "stale", "failing", "cooldown", "never", "paused"]
    last_success_at: datetime | None = None
    last_attempt_at: datetime | None = None
    stale_after_seconds: int | None = None
    consecutive_failures: int = 0
    message: str | None = None
    attribution: str | None = None


class SavedLocationIntersection(BaseModel):
    slug: str
    name: str
    relation: Literal["inside", "nearby"]
    distance_km: float | None = None
    geometry_quality: GeometryQuality | None = None
    alert_id: int | None = None


class HistoricalWeatherQuery(BaseModel):
    """A bounded request future modules can replay without a new pipeline."""

    bbox: tuple[float, float, float, float]
    start: datetime
    end: datetime
    variables: list[str] = Field(min_length=1, max_length=24)
    provider: str | None = None
    product: str | None = None
    resolution: str | None = None
    max_samples: int = Field(default=5000, ge=1, le=50000)


class TimestampedMapLayer(BaseModel):
    """A map layer plus every timestamp needed to avoid mixing times."""

    id: str
    module: Module
    label: str
    kind: Literal["raster", "vector", "alert", "satellite", "station"]
    provider: str
    product: str
    classification: Literal["observation", "forecast", "official_alert", "derived"]
    observed_at: datetime | None = None
    valid_at: datetime | None = None
    issued_at: datetime | None = None
    generated_at: datetime
    units: str | None = None
    coverage: Coverage | None = None
    display_resolution: str | None = None
    state: ContractState = "ok"
    attribution: str | None = None
    limitations: list[str] = Field(default_factory=list)
