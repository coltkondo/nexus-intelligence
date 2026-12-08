"""Read-only STORM weather API.

Every route reads the local archive. No browser request collects from a
provider, and a provider outage is reported as an explicit data state instead
of an empty successful result.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import and_, case, cast, delete, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import JSONPATH, distinct_on
from sqlalchemy.exc import SQLAlchemyError

from app.api_queries import Database, bounds, intersects_bounds
from app.config import Settings
from app.storm import atmosphere, intel, tiles
from app.storm.alerts import SAFETY_NOTICE, alert_kind
from app.storm.collector import (
    BUDGET_WINDOW,
    alerts,
    geometries,
    health,
    locations,
    observations,
    raster_frames,
    raster_products,
    requests,
    runs,
    stations,
    values,
    versions,
)
from app.storm.providers.base import NOTICES, ProviderNotice

router = APIRouter(prefix="/api/storm", tags=["STORM weather"])
DataState = Literal["ok", "degraded", "unavailable"]
AlertState = Literal["active", "scheduled", "expired", "cancelled", "withdrawn"]
ProviderState = Literal["fresh", "stale", "failing", "cooldown", "never"]
INTERVAL_PRODUCTS = {
    "alerts": "storm_alert_interval_seconds",
    "station-metadata": "storm_station_metadata_interval_seconds",
    "station-observations": "storm_observation_interval_seconds",
    "forecast-hourly": "storm_forecast_interval_seconds",
    "forecast-daily": "storm_forecast_interval_seconds",
    "forecast": "storm_forecast_interval_seconds",
    "radar-catalog": "storm_raster_interval_seconds",
    "grid": None,
}
STALE_MULTIPLIER = 3
PROVIDER_RATE_CODES = {"rate_limited", "budget_exhausted", "cooldown", "busy"}


class SourceNotice(BaseModel):
    provider: str
    name: str
    homepage: str
    attribution: str
    license_name: str
    license_url: str
    documentation_url: str | None


def notice(provider: str) -> SourceNotice:
    found: ProviderNotice = NOTICES[provider]
    return SourceNotice.model_validate(found, from_attributes=True)


class Issue(BaseModel):
    provider: str
    product: str
    code: str
    message: str
    last_attempt_at: datetime | None
    consecutive_failures: int


class ProviderStatus(SourceNotice):
    product: str
    state: ProviderState
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    total_failures: int
    last_record_count: int | None
    last_invalid_count: int | None
    cooldown_until: datetime | None
    cache_expires_at: datetime | None
    last_not_modified_at: datetime | None
    scope: str | None


class Counts(BaseModel):
    stations: int
    observations: int
    locations: int
    forecast_runs: int
    forecast_values: int
    alerts_total: int
    alerts_active: int
    raster_products: int
    raster_frames: int


class StormStatus(BaseModel):
    generated_at: datetime
    state: DataState
    partial: bool
    counts: Counts
    providers: list[ProviderStatus]
    latest: dict[str, datetime | None]
    issues: list[Issue]
    attribution: list[SourceNotice]


class ProviderReport(BaseModel):
    generated_at: datetime
    state: DataState
    providers: list[ProviderStatus]
    requests_24h: dict[str, int]
    issues: list[Issue]
    attribution: list[SourceNotice]


class StationObservation(BaseModel):
    observed_at: datetime
    collected_at: datetime
    text_description: str | None
    temperature_c: float | None
    dewpoint_c: float | None
    relative_humidity_pct: float | None
    wind_direction_deg: float | None
    wind_speed_kmh: float | None
    wind_gust_kmh: float | None
    barometric_pressure_hpa: float | None
    sea_level_pressure_hpa: float | None
    visibility_m: float | None
    wind_chill_c: float | None
    heat_index_c: float | None
    cloud_layers: list


class StationSummary(BaseModel):
    id: int
    provider: str
    station_identifier: str
    name: str
    latitude: float
    longitude: float
    elevation_m: float | None
    timezone: str | None
    state_code: str | None
    county: str | None
    station_type: str | None
    aviation_weather_linked: bool
    latest_observation: StationObservation | None
    observation_age_seconds: float | None
    distance_km: float | None = None
    stale: bool = False
    incomplete: bool = False


class StationsResponse(BaseModel):
    generated_at: datetime
    state: DataState
    total: int
    truncated: bool
    items: list[StationSummary]
    source: SourceNotice
    issues: list[Issue]


class StationObservationPage(BaseModel):
    generated_at: datetime
    state: DataState
    station: StationSummary
    hours: int
    count: int
    truncated: bool
    items: list[StationObservation]
    issues: list[Issue]


class ForecastValue(BaseModel):
    valid_at: datetime
    valid_to: datetime | None
    is_daytime: bool | None
    temperature_c: float | None
    temperature_min_c: float | None
    temperature_max_c: float | None
    apparent_temperature_c: float | None
    relative_humidity_pct: float | None
    dewpoint_c: float | None
    precipitation_mm: float | None
    precipitation_probability_pct: float | None
    wind_speed_kmh: float | None
    wind_direction_deg: float | None
    wind_gust_kmh: float | None
    pressure_msl_hpa: float | None
    surface_pressure_hpa: float | None
    cloud_cover_pct: float | None
    visibility_m: float | None
    weather_code: int | None
    short_forecast: str | None
    sunrise_local: str | None = None
    sunset_local: str | None = None


class ForecastRun(BaseModel):
    id: int
    provider: str
    product: str
    model: str | None
    issued_at: datetime | None
    recorded_at: datetime
    last_confirmed_at: datetime
    valid_from: datetime
    valid_to: datetime
    age_seconds: float
    content_hash: str
    source_metadata: dict


class ForecastResponse(BaseModel):
    generated_at: datetime
    state: DataState
    location: str
    provider: str
    product: Literal["hourly", "daily"]
    run: ForecastRun | None
    values: list[ForecastValue]
    available_providers: list[str]
    source: SourceNotice
    partial: bool
    issues: list[Issue]


class LocationSummary(BaseModel):
    slug: str
    name: str
    latitude: float
    longitude: float
    timezone: str
    priority: int
    enabled: bool
    origin: str = "config"
    nws_grid_id: str | None
    nws_grid_x: int | None
    nws_grid_y: int | None
    nws_forecast_zone: str | None
    nws_county_zone: str | None
    nws_fire_weather_zone: str | None
    nws_radar_station: str | None
    grid_resolved_at: datetime | None
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    forecasts: dict[str, datetime | None]


class LocationsResponse(BaseModel):
    generated_at: datetime
    state: DataState
    items: list[LocationSummary]
    sources: list[SourceNotice]
    issues: list[Issue]


class AlertLocation(BaseModel):
    slug: str
    name: str
    timezone: str
    origin: str
    latitude: float
    longitude: float
    geometry_quality: str


class AlertSummary(BaseModel):
    id: int
    provider: str
    provider_alert_id: str
    event: str
    headline: str | None
    area_desc: str | None
    severity: str | None
    certainty: str | None
    urgency: str | None
    status: str | None
    message_type: str | None
    category: str | None
    issuing_office: str | None = None
    kind: str = "other"
    display_priority: int = 0
    source_url: str | None = None
    state: AlertState
    sent_at: datetime | None
    effective_at: datetime | None
    onset_at: datetime | None
    expires_at: datetime | None
    ends_at: datetime | None
    cancelled_at: datetime | None
    withdrawn_at: datetime | None
    first_seen_at: datetime
    last_seen_at: datetime
    zones: list
    geometry_quality: str | None = None
    geometry_available: bool
    saved_locations: list[AlertLocation] = Field(default_factory=list)


class AlertVersion(BaseModel):
    id: int
    event: str
    headline: str | None
    severity: str | None
    status: str | None
    message_type: str | None
    sent_at: datetime | None
    received_at: datetime
    source_url: str | None
    geometry_quality: str


class AlertReference(BaseModel):
    id: str | None
    identifier: str | None
    sender: str | None
    sent: str | None


class AlertRadarContext(BaseModel):
    provider: str
    product: str
    title: str
    frame_time: datetime
    attribution: str
    homepage: str | None


class AlertsResponse(BaseModel):
    generated_at: datetime
    state: DataState
    total: int
    truncated: bool
    items: list[AlertSummary]
    source: SourceNotice
    issues: list[Issue]
    safety_notice: str = SAFETY_NOTICE


class AlertDetail(AlertSummary):
    description: str | None
    instruction: str | None
    response: str | None
    sender_name: str | None
    parameters: dict
    source_metadata: dict
    references: list[AlertReference]
    history: list[AlertVersion]
    geometry: dict | None
    geometry_source: str | None
    radar: list[AlertRadarContext]
    safety_notice: str = SAFETY_NOTICE
    attribution: str


class IntelPlace(BaseModel):
    kind: Literal["location", "point"]
    name: str
    latitude: float
    longitude: float
    timezone: str
    timezone_label: str | None = None
    slug: str | None = None


class IntelSeries(BaseModel):
    provider: str
    product: Literal["hourly", "daily"]
    model: str | None
    issued_at: datetime | None
    recorded_at: datetime | None
    fetched_at: datetime | None
    age_seconds: float | None
    timezone: str | None
    items: list[ForecastValue]


class IntelModeled(BaseModel):
    provider: str
    valid_at: datetime
    value: ForecastValue


class IntelObserved(BaseModel):
    station: StationSummary | None
    latest: StationObservation | None
    history: list[StationObservation]
    distance_km: float | None
    stale: bool
    incomplete: bool
    note: str | None


class LocationIntel(BaseModel):
    generated_at: datetime
    state: DataState
    place: IntelPlace
    observed: IntelObserved
    modeled: IntelModeled | None
    hourly: IntelSeries | None
    daily: IntelSeries | None
    alerts: list[AlertSummary]
    nearby: list[StationSummary]
    sources: list[SourceNotice]
    issues: list[Issue]
    caveats: list[str]


class GeocodeItem(BaseModel):
    id: int | None
    name: str
    admin1: str | None
    country: str | None
    country_code: str | None
    latitude: float
    longitude: float
    timezone: str | None
    population: int | None


class GeocodeResponse(BaseModel):
    query: str
    generated_at: datetime
    items: list[GeocodeItem]
    cached: bool
    source: SourceNotice


class SavedLocationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    timezone: str = Field(default="UTC", pattern=r"^[A-Za-z][A-Za-z0-9_+\-/]{0,63}$")

    @model_validator(mode="after")
    def trim_name(self):
        self.name = " ".join(self.name.split())
        if not self.name:
            raise ValueError("name must not be blank")
        return self


class SavedLocationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=64)
    enabled: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=10000)

    @model_validator(mode="after")
    def trim_name(self):
        if self.name is not None:
            self.name = " ".join(self.name.split())
            if not self.name:
                raise ValueError("name must not be blank")
        return self


class SavedLocationOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slugs: list[str] = Field(min_length=1, max_length=64)


class LocationComparison(BaseModel):
    slug: str
    name: str
    latitude: float
    longitude: float
    timezone: str
    priority: int
    origin: str
    enabled: bool
    observed_temperature_c: float | None
    observed_text: str | None
    observed_at: datetime | None
    observed_age_seconds: float | None
    observed_stale: bool
    station_identifier: str | None
    station_name: str | None
    station_distance_km: float | None
    modeled_temperature_c: float | None
    modeled_apparent_temperature_c: float | None
    modeled_weather_code: int | None
    modeled_at: datetime | None
    modeled_provider: str | None
    today_min_c: float | None
    today_max_c: float | None
    today_precipitation_probability_pct: float | None
    today_weather_code: int | None
    today_provider: str | None
    alerts_active: int
    state: DataState


class LocationComparisons(BaseModel):
    generated_at: datetime
    state: DataState
    items: list[LocationComparison]
    sources: list[SourceNotice]
    issues: list[Issue]


class RasterProductOut(BaseModel):
    provider: str
    product: str
    title: str
    description: str | None
    crs: str
    image_format: str
    temporal_support: str
    attribution: str
    license_name: str | None
    license_url: str | None
    homepage: str | None
    coverage: dict[str, float] | None
    url_template: str
    enabled: bool
    frame_count: int
    newest_frame_at: datetime | None


class RasterFrameOut(BaseModel):
    provider: str
    product: str
    frame_time: datetime
    frame_time_source: Literal["provider", "retrieval"]
    crs: str
    image_format: str
    url: str
    attribution: str
    age_seconds: float


class RasterFramesResponse(BaseModel):
    generated_at: datetime
    state: DataState
    products: list[RasterProductOut]
    frames: list[RasterFrameOut]
    truncated: bool
    sources: list[SourceNotice]
    issues: list[Issue]


class LayerOut(BaseModel):
    id: str
    name: str
    kind: Literal["point", "polygon", "raster"]
    geometry_type: str
    api_path: str | None
    provider: str
    attribution: str
    available: bool
    record_count: int
    coverage: dict[str, float] | None
    caveat: str | None


class LayersResponse(BaseModel):
    generated_at: datetime
    state: DataState
    items: list[LayerOut]
    sources: list[SourceNotice]
    issues: list[Issue]


class StationFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bbox: str | None = Field(
        None,
        max_length=108,
        description="west,south,east,north in WGS84; west > east crosses the antimeridian",
    )
    near: str | None = Field(
        None,
        max_length=48,
        description="latitude,longitude; orders stations by distance",
    )
    radius_km: float = Field(100, ge=1, le=500)
    q: str | None = Field(None, max_length=96)
    state: str | None = Field(None, min_length=2, max_length=8)
    limit: int = Field(100, ge=1, le=500)
    offset: int = Field(0, ge=0, le=10000)

    @model_validator(mode="after")
    def valid_bounds(self):
        if self.bbox is not None:
            bounds(self.bbox)
        if self.near is not None:
            parts = self.near.split(",")
            if len(parts) != 2:
                raise ValueError("near must be latitude,longitude")
            try:
                latitude, longitude = float(parts[0]), float(parts[1])
            except ValueError as error:
                raise ValueError("near must be latitude,longitude") from error
            if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
                raise ValueError("near is outside WGS84 bounds")
        return self


class ObservationFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: int = Field(24, ge=1, le=168)
    limit: int = Field(500, ge=1, le=1000)


class ForecastFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location: str = Field(pattern=r"^[a-z][a-z0-9-]{0,31}$")
    provider: str | None = Field(None, pattern=r"^(nws|open_meteo)$")
    product: Literal["hourly", "daily"] = "hourly"
    hours: int = Field(48, ge=1, le=168)
    limit: int = Field(192, ge=1, le=500)


class AlertFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bbox: str | None = Field(None, max_length=108)
    area: str | None = Field(None, pattern=r"^[A-Za-z0-9]{2,12}$")
    region: str | None = Field(None, pattern=r"^[A-Za-z]{2}$")
    event: str | None = Field(None, max_length=96)
    severity: str | None = Field(None, max_length=24)
    urgency: str | None = Field(None, max_length=24)
    certainty: str | None = Field(None, max_length=24)
    status: str | None = Field(None, max_length=24)
    lifecycle: AlertState | None = None
    office: str | None = Field(None, max_length=160)
    kind: Literal["warning", "watch", "advisory", "statement", "other"] | None = None
    q: str | None = Field(None, max_length=160)
    since_hours: int | None = Field(None, ge=1, le=720)
    sort: Literal["priority", "issued", "expires", "severity"] = "priority"
    active: bool = True
    limit: int = Field(100, ge=1, le=500)
    offset: int = Field(0, ge=0, le=10000)

    @model_validator(mode="after")
    def valid_bounds(self):
        if self.bbox is not None:
            bounds(self.bbox)
        return self


class RasterFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str | None = Field(None, pattern=r"^(nowcoast|iem)$")
    product: str | None = Field(None, max_length=64)
    hours: int = Field(3, ge=1, le=48)
    bbox: str | None = Field(None, max_length=108)
    limit: int = Field(200, ge=1, le=500)

    @model_validator(mode="after")
    def valid_bounds(self):
        if self.bbox is not None:
            bounds(self.bbox)
        return self


class AtmosphereFieldQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bbox: str = Field(
        ...,
        max_length=108,
        description="west,south,east,north in WGS84; the field box must not cross the antimeridian",
    )
    quality: Literal["low", "balanced", "high"] = "balanced"

    @model_validator(mode="after")
    def valid_atmosphere_bounds(self):
        atmosphere.parse_bbox(self.bbox)
        return self


def _now(connection) -> datetime:
    return connection.execute(select(func.now())).scalar_one()


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _provider_http_error(error: Exception, detail: str) -> HTTPException:
    code = str(getattr(error, "code", error))
    if code in PROVIDER_RATE_CODES or code.startswith("http_429"):
        return HTTPException(
            status_code=429,
            detail=f"{detail}: provider request limit reached",
            headers={"Retry-After": "30"},
        )
    return HTTPException(status_code=503, detail=detail)


def _stale_after(settings: Settings, product: str) -> timedelta:
    attribute = INTERVAL_PRODUCTS.get(product)
    if attribute is None:
        return timedelta(days=30)
    seconds = getattr(settings, attribute, 900)
    return timedelta(seconds=STALE_MULTIPLIER * int(seconds))


def _health_rows(connection, providers: list[str] | None = None):
    query = select(health).order_by(health.c.provider, health.c.product)
    if providers:
        query = query.where(health.c.provider.in_(providers))
    return list(connection.execute(query).mappings())


def _provider_state(row, now: datetime, settings: Settings) -> ProviderState:
    if row["cooldown_until"] is not None and row["cooldown_until"] > now:
        return "cooldown"
    if row["last_success_at"] is None:
        return "failing" if row["last_error"] else "never"
    if row["last_error"]:
        return "failing"
    if now - row["last_success_at"] > _stale_after(settings, row["product"]):
        return "stale"
    return "fresh"


def _issues(rows, now: datetime, settings: Settings) -> list[Issue]:
    issues: list[Issue] = []
    for row in rows:
        state = _provider_state(row, now, settings)
        if state == "fresh":
            continue
        code = (
            "cooldown"
            if state == "cooldown"
            else "never_collected"
            if state == "never"
            else "stale"
            if state == "stale"
            else "provider_error"
        )
        message = {
            "cooldown": "Provider asked NEXUS to pause requests",
            "never_collected": "No successful collection recorded yet",
            "stale": "Last successful collection is older than the expected cadence",
            "provider_error": row["last_error"] or "Provider collection is failing",
        }[code]
        issues.append(
            Issue(
                provider=row["provider"],
                product=row["product"],
                code=code,
                message=message,
                last_attempt_at=row["last_attempt_at"],
                consecutive_failures=row["consecutive_failures"],
            )
        )
    return issues


def _data_state(rows, issues: list[Issue], records: int) -> DataState:
    if not rows:
        return "unavailable" if records == 0 else "degraded"
    if records == 0 and any(issue.code == "never_collected" for issue in issues):
        return "unavailable"
    if records == 0 and all(row["last_success_at"] is None for row in rows):
        return "unavailable"
    if issues:
        return "degraded"
    return "ok"


def _provider_statuses(rows, now: datetime, settings: Settings) -> list[ProviderStatus]:
    statuses = []
    for row in rows:
        published = notice(row["provider"])
        statuses.append(
            ProviderStatus(
                **published.model_dump(),
                product=row["product"],
                state=_provider_state(row, now, settings),
                last_attempt_at=row["last_attempt_at"],
                last_success_at=row["last_success_at"],
                last_error=row["last_error"],
                consecutive_failures=row["consecutive_failures"],
                total_failures=row["total_failures"],
                last_record_count=row["last_record_count"],
                last_invalid_count=row["last_invalid_count"],
                cooldown_until=row["cooldown_until"],
                cache_expires_at=row["cache_expires_at"],
                last_not_modified_at=row["last_not_modified_at"],
                scope=row["scope"],
            )
        )
    return statuses


def _observation_payload(row) -> StationObservation:
    return StationObservation(
        observed_at=row.observed_at,
        collected_at=row.collected_at,
        text_description=row.text_description,
        temperature_c=row.temperature_c,
        dewpoint_c=row.dewpoint_c,
        relative_humidity_pct=row.relative_humidity_pct,
        wind_direction_deg=row.wind_direction_deg,
        wind_speed_kmh=row.wind_speed_kmh,
        wind_gust_kmh=row.wind_gust_kmh,
        barometric_pressure_hpa=row.barometric_pressure_hpa,
        sea_level_pressure_hpa=row.sea_level_pressure_hpa,
        visibility_m=row.visibility_m,
        wind_chill_c=row.wind_chill_c,
        heat_index_c=row.heat_index_c,
        cloud_layers=row.cloud_layers,
    )


def _alert_state(row, now: datetime) -> AlertState:
    if row["cancelled_at"] is not None:
        return "cancelled"
    if row["withdrawn_at"] is not None:
        return "withdrawn"
    if row["expires_at"] is not None and row["expires_at"] <= now:
        return "expired"
    if row["ends_at"] is not None and row["ends_at"] <= now:
        return "expired"
    if row["onset_at"] is not None and row["onset_at"] > now:
        return "scheduled"
    return "active"


def _active_clause(now: datetime):
    return and_(
        alerts.c.cancelled_at.is_(None),
        alerts.c.withdrawn_at.is_(None),
        or_(alerts.c.expires_at.is_(None), alerts.c.expires_at > now),
        or_(alerts.c.ends_at.is_(None), alerts.c.ends_at > now),
    )


def _alert_state_clause(state: AlertState, now: datetime):
    cancelled = alerts.c.cancelled_at.is_not(None)
    withdrawn = alerts.c.withdrawn_at.is_not(None)
    # A missing expiry bound must not turn the whole predicate into SQL NULL.
    # Without the explicit IS NOT NULL branches, every alert that omits either
    # expires_at or ends_at disappears from lifecycle-filtered results.
    expired = or_(
        and_(alerts.c.expires_at.is_not(None), alerts.c.expires_at <= now),
        and_(alerts.c.ends_at.is_not(None), alerts.c.ends_at <= now),
    )
    if state == "cancelled":
        return cancelled
    if state == "withdrawn":
        return and_(~cancelled, withdrawn)
    if state == "expired":
        return and_(~cancelled, ~withdrawn, expired)
    if state == "scheduled":
        return and_(
            ~cancelled,
            ~withdrawn,
            ~expired,
            alerts.c.onset_at > now,
        )
    return and_(
        ~cancelled,
        ~withdrawn,
        ~expired,
        or_(alerts.c.onset_at.is_(None), alerts.c.onset_at <= now),
    )


def _alert_kind_clause(kind: str):
    patterns = {
        "warning": alerts.c.event.ilike("%warning%"),
        "watch": alerts.c.event.ilike("%watch%"),
        "advisory": alerts.c.event.ilike("%advisory%"),
        "statement": alerts.c.event.ilike("%statement%"),
    }
    if kind == "other":
        return ~or_(*patterns.values())
    return patterns.get(kind, alerts.c.id.is_(None))


def _geometry_meta(connection, alert_ids: list[int]) -> dict[int, dict]:
    if not alert_ids:
        return {}
    rows = connection.execute(
        select(
            geometries.c.alert_id,
            geometries.c.source,
            geometries.c.quality,
            geometries.c.zone_ids,
            geometries.c.resolved_zone_ids,
        ).where(geometries.c.alert_id.in_(alert_ids))
    ).mappings()
    return {row["alert_id"]: dict(row) for row in rows}


def _saved_locations_for_alerts(
    connection, alert_ids: list[int]
) -> dict[int, list[AlertLocation]]:
    if not alert_ids:
        return {}
    rows = connection.execute(
        select(
            geometries.c.alert_id,
            geometries.c.quality,
            locations.c.slug,
            locations.c.name,
            locations.c.timezone,
            locations.c.origin,
            func.ST_Y(locations.c.location).label("latitude"),
            func.ST_X(locations.c.location).label("longitude"),
        )
        .join(
            locations,
            func.ST_Intersects(geometries.c.geometry, locations.c.location),
        )
        .where(
            geometries.c.alert_id.in_(alert_ids),
            locations.c.enabled.is_(True),
        )
        .order_by(locations.c.priority, locations.c.slug)
    ).mappings()
    found: dict[int, list[AlertLocation]] = {}
    seen: set[tuple[int, str]] = set()
    for row in rows:
        key = (row["alert_id"], row["slug"])
        if key in seen:
            continue
        seen.add(key)
        found.setdefault(row["alert_id"], []).append(
            AlertLocation(
                slug=row["slug"],
                name=row["name"],
                timezone=row["timezone"],
                origin=row["origin"],
                latitude=row["latitude"],
                longitude=row["longitude"],
                geometry_quality=row["quality"],
            )
        )
    return found


def _source_url(row) -> str | None:
    if row["source_url"]:
        return row["source_url"]
    if row["provider"] == "nws":
        return f"https://api.weather.gov/alerts/{row['provider_alert_id']}"
    return None


def _alert_summary(
    row,
    now: datetime,
    *,
    geometry: dict | None = None,
    saved_locations: list[AlertLocation] | None = None,
) -> AlertSummary:
    return AlertSummary(
        id=row["id"],
        provider=row["provider"],
        provider_alert_id=row["provider_alert_id"],
        event=row["event"],
        headline=row["headline"],
        area_desc=row["area_desc"],
        severity=row["severity"],
        certainty=row["certainty"],
        urgency=row["urgency"],
        status=row["status"],
        message_type=row["message_type"],
        category=row["category"],
        issuing_office=row.get("issuing_office") or row.get("sender_name"),
        kind=alert_kind(row["event"]),
        display_priority=row["display_priority"] or 0,
        source_url=_source_url(row),
        state=_alert_state(row, now),
        sent_at=row["sent_at"],
        effective_at=row["effective_at"],
        onset_at=row["onset_at"],
        expires_at=row["expires_at"],
        ends_at=row["ends_at"],
        cancelled_at=row["cancelled_at"],
        withdrawn_at=row["withdrawn_at"],
        first_seen_at=row["first_seen_at"],
        last_seen_at=row["last_seen_at"],
        zones=row["zones"],
        geometry_quality=(geometry or {}).get("quality"),
        geometry_available=geometry is not None,
        saved_locations=saved_locations or [],
    )


def _station_summary(
    row,
    observation,
    now: datetime,
    settings: Settings,
    distance_km: float | None = None,
) -> StationSummary:
    age = (
        (now - observation.observed_at).total_seconds()
        if observation is not None
        else None
    )
    # NWS stations often report hourly even though the collector polls faster.
    # A 90-minute floor prevents a normal hourly report from being labelled stale.
    threshold = max(
        5400.0, float(settings.storm_observation_interval_seconds) * STALE_MULTIPLIER
    )
    incomplete = observation is None or (
        observation.temperature_c is None
        and observation.wind_speed_kmh is None
        and observation.text_description is None
    )
    return StationSummary(
        id=row["id"],
        provider=row["provider"],
        station_identifier=row["station_identifier"],
        name=row["name"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        elevation_m=row["elevation_m"],
        timezone=row["timezone"],
        state_code=row["state"],
        county=row["county"],
        station_type=row["station_type"],
        aviation_weather_linked=row["aviation_icao"] is not None,
        latest_observation=(
            _observation_payload(observation) if observation is not None else None
        ),
        observation_age_seconds=age,
        distance_km=distance_km,
        stale=bool(age is not None and age > threshold),
        incomplete=incomplete,
    )


def _forecast_value(row) -> ForecastValue:
    metadata = row.get("source_metadata") or {}
    return ForecastValue(
        **{
            name: row[name]
            for name in ForecastValue.model_fields
            if name in row and name not in {"sunrise_local", "sunset_local"}
        },
        sunrise_local=metadata.get("sunrise_local"),
        sunset_local=metadata.get("sunset_local"),
    )


def _point_sql(latitude: float, longitude: float):
    return func.ST_SetSRID(func.ST_MakePoint(longitude, latitude), 4326)


def _intel_value(point) -> ForecastValue:
    payload = {
        name: getattr(point, name)
        for name in ForecastValue.model_fields
        if hasattr(point, name)
    }
    payload["sunrise_local"] = point.source_metadata.get("sunrise_local")
    payload["sunset_local"] = point.source_metadata.get("sunset_local")
    return ForecastValue(**payload)


def _nearby_stations(
    connection,
    latitude: float,
    longitude: float,
    now: datetime,
    settings: Settings,
    *,
    radius_km: float = 100.0,
    limit: int = 5,
) -> list[StationSummary]:
    point = _point_sql(latitude, longitude)
    distance = func.ST_DistanceSphere(stations.c.location, point)
    rows = list(
        connection.execute(
            select(
                stations,
                func.ST_X(stations.c.location).label("longitude"),
                func.ST_Y(stations.c.location).label("latitude"),
                distance.label("distance_m"),
            )
            .where(distance <= radius_km * 1000)
            .order_by(distance)
            .limit(limit)
        ).mappings()
    )
    if not rows:
        return []
    identifiers = [row["id"] for row in rows]
    newest = (
        select(
            observations.c.station_id,
            func.max(observations.c.observed_at).label("observed_at"),
        )
        .where(observations.c.station_id.in_(identifiers))
        .group_by(observations.c.station_id)
        .subquery()
    )
    latest = {
        record["station_id"]: record
        for record in connection.execute(
            select(observations).join(
                newest,
                and_(
                    observations.c.station_id == newest.c.station_id,
                    observations.c.observed_at == newest.c.observed_at,
                ),
            )
        ).mappings()
    }
    return [
        _station_summary(
            row,
            latest.get(row["id"]),
            now,
            settings,
            distance_km=round(float(row["distance_m"]) / 1000, 2),
        )
        for row in rows
    ]


def _station_history(
    connection, station_id: int, now: datetime, *, hours: int = 12, limit: int = 144
) -> list[StationObservation]:
    rows = list(
        connection.execute(
            select(observations)
            .where(
                observations.c.station_id == station_id,
                observations.c.observed_at >= now - timedelta(hours=hours),
            )
            .order_by(observations.c.observed_at)
            .limit(limit)
        ).mappings()
    )
    return [_observation_payload(row) for row in rows]


def _point_alerts(
    connection,
    latitude: float,
    longitude: float,
    zones: list[str],
    now: datetime,
    *,
    limit: int = 12,
) -> list[AlertSummary]:
    point = _point_sql(latitude, longitude)
    geometry_hit = (
        select(func.count())
        .select_from(geometries)
        .where(
            geometries.c.alert_id == alerts.c.id,
            func.ST_Intersects(geometries.c.geometry, point),
        )
        .scalar_subquery()
    )
    clauses = [geometry_hit > 0]
    clauses.extend(alerts.c.zones.contains([zone]) for zone in zones if zone)
    rows = list(
        connection.execute(
            select(alerts)
            .where(_active_clause(now), or_(*clauses))
            .order_by(alerts.c.sent_at.desc().nullslast(), alerts.c.id.desc())
            .limit(limit)
        ).mappings()
    )
    identifiers = [row["id"] for row in rows]
    metadata = _geometry_meta(connection, identifiers)
    saved = _saved_locations_for_alerts(connection, identifiers)
    return [
        _alert_summary(
            row,
            now,
            geometry=metadata.get(row["id"]),
            saved_locations=saved.get(row["id"]),
        )
        for row in rows
    ]


def _coverage_overlaps(filters: RasterFilters):
    west, south, east, north = bounds(filters.bbox)
    boxes = [(west, east)] if west < east else [(west, 180.0), (-180.0, east)]
    return or_(
        *(
            and_(
                raster_frames.c.coverage_min_lon <= right,
                raster_frames.c.coverage_max_lon >= left,
                raster_frames.c.coverage_min_lat <= north,
                raster_frames.c.coverage_max_lat >= south,
            )
            for left, right in boxes
        )
    )


@router.get("/status", response_model=StormStatus)
def storm_status(connection: Database, request: Request) -> StormStatus:
    settings = _settings(request)
    now = _now(connection)
    rows = _health_rows(connection)
    issues = _issues(rows, now, settings)
    counts = Counts(
        stations=connection.execute(
            select(func.count()).select_from(stations)
        ).scalar_one(),
        observations=connection.execute(
            select(func.count()).select_from(observations)
        ).scalar_one(),
        locations=connection.execute(
            select(func.count()).select_from(locations)
        ).scalar_one(),
        forecast_runs=connection.execute(
            select(func.count()).select_from(runs)
        ).scalar_one(),
        forecast_values=connection.execute(
            select(func.count()).select_from(values)
        ).scalar_one(),
        alerts_total=connection.execute(
            select(func.count()).select_from(alerts)
        ).scalar_one(),
        alerts_active=connection.execute(
            select(func.count()).select_from(alerts).where(_active_clause(now))
        ).scalar_one(),
        raster_products=connection.execute(
            select(func.count()).select_from(raster_products)
        ).scalar_one(),
        raster_frames=connection.execute(
            select(func.count()).select_from(raster_frames)
        ).scalar_one(),
    )
    total_records = (
        counts.stations
        + counts.observations
        + counts.forecast_runs
        + counts.alerts_total
        + counts.raster_products
    )
    state = _data_state(rows, issues, total_records)
    latest = {
        "observation": connection.execute(
            select(func.max(observations.c.observed_at))
        ).scalar_one(),
        "alert": connection.execute(
            select(func.max(alerts.c.last_seen_at))
        ).scalar_one(),
        "forecast": connection.execute(
            select(func.max(runs.c.recorded_at))
        ).scalar_one(),
        "raster_frame": connection.execute(
            select(func.max(raster_frames.c.frame_time))
        ).scalar_one(),
    }
    providers = _provider_statuses(rows, now, settings)
    return StormStatus(
        generated_at=now,
        state=state,
        partial=state != "ok" and total_records > 0,
        counts=counts,
        providers=providers,
        latest=latest,
        issues=issues,
        attribution=[
            notice(provider)
            for provider in ("nws", "open_meteo", "nowcoast", "iem", "nasa_gibs")
        ],
    )


@router.get("/providers", response_model=ProviderReport)
def storm_providers(connection: Database, request: Request) -> ProviderReport:
    settings = _settings(request)
    now = _now(connection)
    rows = _health_rows(connection)
    issues = _issues(rows, now, settings)
    usage = {
        provider: count
        for provider, count in connection.execute(
            select(requests.c.provider, func.count())
            .where(requests.c.requested_at > now - BUDGET_WINDOW)
            .group_by(requests.c.provider)
        )
    }
    has_data = connection.execute(
        select(func.count()).select_from(stations)
    ).scalar_one()
    return ProviderReport(
        generated_at=now,
        state=_data_state(rows, issues, has_data),
        providers=_provider_statuses(rows, now, settings),
        requests_24h=usage,
        issues=issues,
        attribution=[
            notice(provider)
            for provider in ("nws", "open_meteo", "nowcoast", "iem", "nasa_gibs")
        ],
    )


@router.get("/stations", response_model=StationsResponse)
def station_list(
    filters: Annotated[StationFilters, Query()],
    connection: Database,
    request: Request,
) -> StationsResponse:
    settings = _settings(request)
    now = _now(connection)
    base = select(stations)
    distance = None
    if filters.near is not None:
        latitude, longitude = (float(part) for part in filters.near.split(","))
        distance = func.ST_DistanceSphere(
            stations.c.location, _point_sql(latitude, longitude)
        )
        base = base.where(distance <= filters.radius_km * 1000)
    if filters.bbox is not None:
        base = base.where(intersects_bounds(stations.c.location, filters.bbox))
    if filters.q:
        pattern = f"%{filters.q.strip()}%"
        base = base.where(
            or_(
                stations.c.station_identifier.ilike(pattern),
                stations.c.name.ilike(pattern),
                stations.c.county.ilike(pattern),
            )
        )
    if filters.state:
        base = base.where(stations.c.state == filters.state.upper())
    total = connection.execute(
        select(func.count()).select_from(base.subquery())
    ).scalar_one()
    columns = [
        stations,
        func.ST_X(stations.c.location).label("longitude"),
        func.ST_Y(stations.c.location).label("latitude"),
    ]
    if distance is not None:
        columns.append(distance.label("distance_m"))
    rows = list(
        connection.execute(
            select(*columns)
            .where(stations.c.id.in_(select(base.subquery().c.id)))
            .order_by(
                distance if distance is not None else stations.c.station_identifier
            )
            .limit(filters.limit)
            .offset(filters.offset)
        ).mappings()
    )
    latest: dict[int, object] = {}
    if rows:
        identifiers = [row["id"] for row in rows]
        newest = (
            select(
                observations.c.station_id,
                func.max(observations.c.observed_at).label("observed_at"),
            )
            .where(observations.c.station_id.in_(identifiers))
            .group_by(observations.c.station_id)
            .subquery()
        )
        for record in connection.execute(
            select(observations).join(
                newest,
                and_(
                    observations.c.station_id == newest.c.station_id,
                    observations.c.observed_at == newest.c.observed_at,
                ),
            )
        ).mappings():
            latest[record["station_id"]] = record
    items = [
        _station_summary(
            row,
            latest.get(row["id"]),
            now,
            settings,
            distance_km=(
                round(float(row["distance_m"]) / 1000, 2)
                if distance is not None and row.get("distance_m") is not None
                else None
            ),
        )
        for row in rows
    ]
    health_rows = _health_rows(connection, ["nws"])
    issues = _issues(health_rows, now, settings)
    records = connection.execute(
        select(func.count()).select_from(stations)
    ).scalar_one()
    return StationsResponse(
        generated_at=now,
        state=_data_state(health_rows, issues, records),
        total=total,
        truncated=total > filters.offset + len(items),
        items=items,
        source=notice("nws"),
        issues=issues,
    )


@router.get(
    "/stations/{identifier}/observations", response_model=StationObservationPage
)
def station_observations(
    identifier: Annotated[str, Path(pattern=r"^[A-Za-z0-9]{1,16}$")],
    filters: Annotated[ObservationFilters, Query()],
    connection: Database,
    request: Request,
) -> StationObservationPage:
    settings = _settings(request)
    now = _now(connection)
    key = identifier.strip()
    matches = stations.c.station_identifier == key.upper()
    if key.isdigit():
        matches = or_(matches, stations.c.id == int(key))
    station = (
        connection.execute(
            select(
                stations,
                func.ST_X(stations.c.location).label("longitude"),
                func.ST_Y(stations.c.location).label("latitude"),
            ).where(
                matches,
                stations.c.provider == "nws",
            )
        )
        .mappings()
        .one_or_none()
    )
    if station is None:
        raise HTTPException(404, "Weather station not found")
    cutoff = now - timedelta(hours=filters.hours)
    rows = list(
        connection.execute(
            select(observations)
            .where(
                observations.c.station_id == station["id"],
                observations.c.observed_at >= cutoff,
            )
            .order_by(observations.c.observed_at.desc())
            .limit(filters.limit + 1)
        ).mappings()
    )
    truncated = len(rows) > filters.limit
    items = [_observation_payload(row) for row in reversed(rows[: filters.limit])]
    latest = rows[0] if rows else None
    health_rows = _health_rows(connection, ["nws"])
    issues = _issues(health_rows, now, settings)
    detail = _station_summary(station, latest, now, settings)
    return StationObservationPage(
        generated_at=now,
        state=_data_state(health_rows, issues, 1 if items else 0),
        station=detail,
        hours=filters.hours,
        count=len(items),
        truncated=truncated,
        items=items,
        issues=issues,
    )


@router.get("/locations", response_model=LocationsResponse)
def storm_locations(connection: Database, request: Request) -> LocationsResponse:
    settings = _settings(request)
    now = _now(connection)
    rows = list(
        connection.execute(
            select(
                locations,
                func.ST_X(locations.c.location).label("longitude"),
                func.ST_Y(locations.c.location).label("latitude"),
            ).order_by(locations.c.priority, locations.c.slug)
        ).mappings()
    )
    newest = list(
        connection.execute(
            select(
                runs.c.location_id,
                runs.c.provider,
                runs.c.product,
                runs.c.recorded_at,
            )
            .ext(distinct_on(runs.c.location_id, runs.c.provider, runs.c.product))
            .order_by(
                runs.c.location_id,
                runs.c.provider,
                runs.c.product,
                runs.c.recorded_at.desc(),
            )
        ).mappings()
    )
    forecasts: dict[int, dict[str, datetime | None]] = {}
    for row in newest:
        forecasts.setdefault(row["location_id"], {})[
            f"{row['provider']}:{row['product']}"
        ] = row["recorded_at"]
    items = [
        LocationSummary(
            slug=row["slug"],
            name=row["name"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            timezone=row["timezone"],
            priority=row["priority"],
            enabled=row["enabled"],
            origin=row["origin"],
            nws_grid_id=row["nws_grid_id"],
            nws_grid_x=row["nws_grid_x"],
            nws_grid_y=row["nws_grid_y"],
            nws_forecast_zone=row["nws_forecast_zone"],
            nws_county_zone=row["nws_county_zone"],
            nws_fire_weather_zone=row["nws_fire_weather_zone"],
            nws_radar_station=row["nws_radar_station"],
            grid_resolved_at=row["grid_resolved_at"],
            last_attempt_at=row["last_attempt_at"],
            last_success_at=row["last_success_at"],
            last_error=row["last_error"],
            consecutive_failures=row["consecutive_failures"],
            forecasts=forecasts.get(row["id"], {}),
        )
        for row in rows
    ]
    health_rows = _health_rows(connection, ["nws", "open_meteo"])
    issues = _issues(health_rows, now, settings)
    return LocationsResponse(
        generated_at=now,
        state=_data_state(health_rows, issues, len(items)),
        items=items,
        sources=[notice("nws"), notice("open_meteo")],
        issues=issues,
    )


@router.get("/forecast", response_model=ForecastResponse)
def forecast(
    filters: Annotated[ForecastFilters, Query()],
    connection: Database,
    request: Request,
) -> ForecastResponse:
    settings = _settings(request)
    now = _now(connection)
    location = (
        connection.execute(
            select(locations).where(locations.c.slug == filters.location)
        )
        .mappings()
        .one_or_none()
    )
    if location is None:
        raise HTTPException(404, "Forecast location not found")
    candidates = [filters.provider] if filters.provider else ["nws", "open_meteo"]
    run = None
    for provider in candidates:
        found = (
            connection.execute(
                select(runs)
                .where(
                    runs.c.location_id == location["id"],
                    runs.c.provider == provider,
                    runs.c.product == filters.product,
                )
                .order_by(runs.c.recorded_at.desc(), runs.c.id.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        if found is not None:
            run = found
            break
    available = [
        provider
        for provider in ("nws", "open_meteo")
        if connection.execute(
            select(runs.c.id)
            .where(
                runs.c.location_id == location["id"],
                runs.c.provider == provider,
                runs.c.product == filters.product,
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    ]
    items: list[ForecastValue] = []
    if run is not None:
        horizon = now + timedelta(hours=filters.hours)
        rows = connection.execute(
            select(values)
            .where(
                values.c.run_id == run["id"],
                values.c.valid_at >= now - timedelta(hours=1),
                values.c.valid_at <= horizon,
            )
            .order_by(values.c.valid_at)
            .limit(filters.limit)
        ).mappings()
        items = [_forecast_value(row) for row in rows]
    health_rows = [
        row
        for row in _health_rows(connection, ["nws", "open_meteo"])
        if row["product"] in {f"forecast-{filters.product}", "forecast"}
    ]
    issues = _issues(health_rows, now, settings)
    provider = run["provider"] if run is not None else candidates[0]
    return ForecastResponse(
        generated_at=now,
        state=(
            _data_state(health_rows, issues, 1 if run is not None else 0)
            if run is not None
            else "unavailable"
        ),
        location=location["slug"],
        provider=provider,
        product=filters.product,
        run=(
            ForecastRun(
                id=run["id"],
                provider=run["provider"],
                product=run["product"],
                model=run["model"],
                issued_at=run["issued_at"],
                recorded_at=run["recorded_at"],
                last_confirmed_at=run["last_confirmed_at"],
                valid_from=run["valid_from"],
                valid_to=run["valid_to"],
                age_seconds=(now - run["recorded_at"]).total_seconds(),
                content_hash=run["content_hash"],
                source_metadata=run["source_metadata"],
            )
            if run is not None
            else None
        ),
        values=items,
        available_providers=available,
        source=notice(provider),
        partial=bool(issues),
        issues=issues,
    )


def _alert_query(filters: AlertFilters, now: datetime):
    base = select(alerts)
    if filters.active:
        base = base.where(_active_clause(now))
    if filters.lifecycle is not None:
        base = base.where(_alert_state_clause(filters.lifecycle, now))
    if filters.area:
        base = base.where(alerts.c.zones.contains([filters.area.upper()]))
    if filters.region:
        region = filters.region.upper()
        base = base.where(
            func.jsonb_path_exists(
                alerts.c.zones,
                cast(f'$[*] ? (@ starts with "{region}")', JSONPATH),
            )
        )
    if filters.event:
        base = base.where(alerts.c.event.ilike(f"%{filters.event.strip()}%"))
    if filters.kind:
        base = base.where(_alert_kind_clause(filters.kind))
    if filters.office:
        base = base.where(
            func.coalesce(alerts.c.issuing_office, alerts.c.sender_name)
            == filters.office
        )
    if filters.q:
        pattern = f"%{filters.q.strip()}%"
        base = base.where(
            or_(
                alerts.c.event.ilike(pattern),
                alerts.c.headline.ilike(pattern),
                alerts.c.area_desc.ilike(pattern),
                alerts.c.description.ilike(pattern),
            )
        )
    if filters.since_hours is not None:
        base = base.where(
            alerts.c.sent_at >= now - timedelta(hours=filters.since_hours)
        )
    for field, value in (
        ("severity", filters.severity),
        ("urgency", filters.urgency),
        ("certainty", filters.certainty),
        ("status", filters.status),
    ):
        if value:
            base = base.where(getattr(alerts.c, field) == value)
    if filters.bbox is not None:
        base = base.where(
            alerts.c.id.in_(
                select(geometries.c.alert_id).where(
                    intersects_bounds(geometries.c.geometry, filters.bbox)
                )
            )
        )
    return base


def _alert_health(connection):
    return list(
        connection.execute(
            select(health).where(
                health.c.provider == "nws", health.c.product == "alerts"
            )
        ).mappings()
    )


def _alert_order(filters: AlertFilters):
    if filters.sort == "issued":
        return (alerts.c.sent_at.desc().nullslast(), alerts.c.id.desc())
    if filters.sort == "expires":
        return (alerts.c.expires_at.asc().nullslast(), alerts.c.id.desc())
    if filters.sort == "severity":
        return (
            case(
                (alerts.c.severity == "Extreme", 4),
                (alerts.c.severity == "Severe", 3),
                (alerts.c.severity == "Moderate", 2),
                (alerts.c.severity == "Minor", 1),
                else_=0,
            ).desc(),
            alerts.c.sent_at.desc().nullslast(),
            alerts.c.id.desc(),
        )
    return (
        alerts.c.display_priority.desc(),
        alerts.c.sent_at.desc().nullslast(),
        alerts.c.id.desc(),
    )


def _alert_history(connection, alert_id: int) -> list[AlertVersion]:
    rows = connection.execute(
        select(versions)
        .where(versions.c.alert_id == alert_id)
        .order_by(versions.c.received_at, versions.c.id)
    ).mappings()
    return [
        AlertVersion(
            id=row["id"],
            event=row["event"],
            headline=row["headline"],
            severity=row["severity"],
            status=row["status"],
            message_type=row["message_type"],
            sent_at=row["sent_at"],
            received_at=row["received_at"],
            source_url=row["source_url"],
            geometry_quality=row["geometry_quality"],
        )
        for row in rows
    ]


def _alert_references(row) -> list[AlertReference]:
    result: list[AlertReference] = []
    for item in row["references"] or []:
        if not isinstance(item, dict):
            continue
        result.append(
            AlertReference(
                id=item.get("id") if isinstance(item.get("id"), str) else None,
                identifier=item.get("identifier")
                if isinstance(item.get("identifier"), str)
                else None,
                sender=item.get("sender")
                if isinstance(item.get("sender"), str)
                else None,
                sent=item.get("sent") if isinstance(item.get("sent"), str) else None,
            )
        )
    return result


def _radar_context(connection, alert_id: int) -> list[AlertRadarContext]:
    extent = connection.execute(
        select(
            func.ST_XMin(geometries.c.geometry),
            func.ST_YMin(geometries.c.geometry),
            func.ST_XMax(geometries.c.geometry),
            func.ST_YMax(geometries.c.geometry),
        ).where(geometries.c.alert_id == alert_id)
    ).one_or_none()
    if extent is None:
        return []
    if extent[0] is None:
        return []
    west, south, east, north = (float(value) for value in extent)
    rows = connection.execute(
        select(
            raster_frames.c.provider,
            raster_frames.c.product,
            raster_frames.c.frame_time,
            raster_frames.c.attribution,
            raster_products.c.title,
            raster_products.c.homepage,
        )
        .join(
            raster_products,
            and_(
                raster_products.c.provider == raster_frames.c.provider,
                raster_products.c.product == raster_frames.c.product,
            ),
        )
        .where(
            raster_products.c.enabled.is_(True),
            raster_frames.c.coverage_min_lon <= east,
            raster_frames.c.coverage_max_lon >= west,
            raster_frames.c.coverage_min_lat <= north,
            raster_frames.c.coverage_max_lat >= south,
        )
        .order_by(raster_frames.c.frame_time.desc())
        .limit(60)
    ).mappings()
    found: list[AlertRadarContext] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        key = (row["provider"], row["product"])
        if key in seen:
            continue
        seen.add(key)
        found.append(
            AlertRadarContext(
                provider=row["provider"],
                product=row["product"],
                title=row["title"],
                frame_time=row["frame_time"],
                attribution=row["attribution"],
                homepage=row["homepage"],
            )
        )
        if len(found) >= 4:
            break
    return found


@router.get("/alerts", response_model=AlertsResponse)
def alert_list(
    filters: Annotated[AlertFilters, Query()],
    connection: Database,
    request: Request,
) -> AlertsResponse:
    settings = _settings(request)
    now = _now(connection)
    base = _alert_query(filters, now)
    total = connection.execute(
        select(func.count()).select_from(base.subquery())
    ).scalar_one()
    rows = list(
        connection.execute(
            select(alerts)
            .where(alerts.c.id.in_(select(base.subquery().c.id)))
            .order_by(*_alert_order(filters))
            .limit(filters.limit)
            .offset(filters.offset)
        ).mappings()
    )
    health_rows = _alert_health(connection)
    issues = _issues(health_rows, now, settings)
    records = connection.execute(select(func.count()).select_from(alerts)).scalar_one()
    identifiers = [row["id"] for row in rows]
    metadata = _geometry_meta(connection, identifiers)
    saved = _saved_locations_for_alerts(connection, identifiers)
    return AlertsResponse(
        generated_at=now,
        state=_data_state(health_rows, issues, records),
        total=total,
        truncated=total > filters.offset + len(rows),
        items=[
            _alert_summary(
                row,
                now,
                geometry=metadata.get(row["id"]),
                saved_locations=saved.get(row["id"]),
            )
            for row in rows
        ],
        source=notice("nws"),
        issues=issues,
    )


@router.get("/alerts/geojson")
def alert_geojson(
    filters: Annotated[AlertFilters, Query()],
    connection: Database,
    request: Request,
):
    now = _now(connection)
    base = _alert_query(filters, now)
    rows = list(
        connection.execute(
            select(
                alerts,
                func.ST_AsGeoJSON(geometries.c.geometry).label("geojson"),
                geometries.c.quality,
            )
            .join(geometries, geometries.c.alert_id == alerts.c.id)
            .where(alerts.c.id.in_(select(base.subquery().c.id)))
            .order_by(*_alert_order(filters))
            .limit(filters.limit)
            .offset(filters.offset)
        ).mappings()
    )
    settings = _settings(request)
    health_rows = _alert_health(connection)
    issues = _issues(health_rows, now, settings)
    records = connection.execute(select(func.count()).select_from(alerts)).scalar_one()
    features = []
    for row in rows:
        geometry = json.loads(row["geojson"])
        expires_at = row["expires_at"] or row["ends_at"]
        expiring_soon = expires_at is not None and expires_at <= now + timedelta(
            minutes=60
        )
        features.append(
            {
                "type": "Feature",
                "id": row["id"],
                "geometry": geometry,
                "properties": {
                    "id": row["id"],
                    "provider": row["provider"],
                    "provider_alert_id": row["provider_alert_id"],
                    "event": row["event"],
                    "kind": alert_kind(row["event"]),
                    "severity": row["severity"],
                    "urgency": row["urgency"],
                    "certainty": row["certainty"],
                    "office": row["issuing_office"],
                    "state": _alert_state(row, now),
                    "headline": row["headline"],
                    "area_desc": row["area_desc"],
                    "sent_at": row["sent_at"].isoformat() if row["sent_at"] else None,
                    "expires_at": row["expires_at"].isoformat()
                    if row["expires_at"]
                    else None,
                    "ends_at": row["ends_at"].isoformat() if row["ends_at"] else None,
                    "geometry_quality": row["quality"],
                    "display_priority": row["display_priority"],
                    "expiring_soon": expiring_soon,
                    "source_url": _source_url(row),
                },
            }
        )
    return JSONResponse(
        {
            "type": "FeatureCollection",
            "generated_at": now.isoformat(),
            "feed_state": _data_state(health_rows, issues, records),
            "issues": [issue.model_dump(mode="json") for issue in issues],
            "features": features,
        }
    )


@router.get("/alerts/{alert_id}", response_model=AlertDetail)
def alert_detail(
    alert_id: Annotated[int, Path(ge=1)],
    connection: Database,
) -> AlertDetail:
    now = _now(connection)
    row = (
        connection.execute(select(alerts).where(alerts.c.id == alert_id))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "Weather alert not found")
    geometry_row = (
        connection.execute(
            select(
                geometries.c.source,
                geometries.c.quality,
                geometries.c.zone_ids,
                geometries.c.resolved_zone_ids,
                func.ST_AsGeoJSON(geometries.c.geometry).label("geojson"),
            ).where(geometries.c.alert_id == alert_id)
        )
        .mappings()
        .one_or_none()
    )
    saved = _saved_locations_for_alerts(connection, [alert_id]).get(alert_id, [])
    summary = _alert_summary(
        row,
        now,
        geometry=dict(geometry_row) if geometry_row is not None else None,
        saved_locations=saved,
    )
    payload = {
        **summary.model_dump(),
        "description": row["description"],
        "instruction": row["instruction"],
        "response": row["response"],
        "sender_name": row["sender_name"],
        "issuing_office": row["issuing_office"],
        "parameters": row["parameters"],
        "source_metadata": row["source_metadata"],
        "references": _alert_references(row),
        "history": _alert_history(connection, alert_id),
        "geometry": (
            json.loads(geometry_row["geojson"]) if geometry_row is not None else None
        ),
        "geometry_source": (
            "provider_polygon"
            if geometry_row is not None and geometry_row["source"] == "polygon"
            else "zone_union"
            if geometry_row is not None
            else None
        ),
        "saved_locations": saved,
        "radar": _radar_context(connection, alert_id),
        "attribution": NOTICES["nws"].attribution,
    }
    return AlertDetail.model_validate(payload)


def _latest_run(connection, location_id: int, provider: str, product: str):
    return (
        connection.execute(
            select(runs)
            .where(
                runs.c.location_id == location_id,
                runs.c.provider == provider,
                runs.c.product == product,
            )
            .order_by(runs.c.recorded_at.desc(), runs.c.id.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )


def _stored_series(
    connection,
    run,
    now: datetime,
    product: Literal["hourly", "daily"],
    timezone: str,
) -> IntelSeries | None:
    if run is None:
        return None
    if product == "hourly":
        lower, upper, limit = now - timedelta(hours=1), now + timedelta(hours=48), 72
    else:
        # Include the current local day even late in the evening.
        lower, upper, limit = now - timedelta(hours=36), now + timedelta(days=8), 20
    rows = list(
        connection.execute(
            select(values)
            .where(
                values.c.run_id == run["id"],
                values.c.valid_at >= lower,
                values.c.valid_at <= upper,
            )
            .order_by(values.c.valid_at)
            .limit(limit)
        ).mappings()
    )
    return IntelSeries(
        provider=run["provider"],
        product=product,
        model=run["model"],
        issued_at=run["issued_at"],
        recorded_at=run["recorded_at"],
        fetched_at=None,
        age_seconds=(now - run["recorded_at"]).total_seconds(),
        timezone=timezone,
        items=[_forecast_value(row) for row in rows],
    )


def _modeled_current(series: IntelSeries | None, now: datetime) -> IntelModeled | None:
    if series is None:
        return None
    candidates = [item for item in series.items if item.temperature_c is not None]
    if not candidates:
        return None
    closest = min(
        candidates, key=lambda item: abs((item.valid_at - now).total_seconds())
    )
    if abs((closest.valid_at - now).total_seconds()) > 3 * 3600:
        return None
    return IntelModeled(
        provider=series.provider, valid_at=closest.valid_at, value=closest
    )


def _forecast_issues(connection, now: datetime, settings: Settings) -> list[Issue]:
    health_rows = [
        row
        for row in _health_rows(connection, ["nws", "open_meteo"])
        if row["product"].startswith("forecast") or row["product"] == "grid"
    ]
    return _issues(health_rows, now, settings)


def _observed_block(
    connection, nearby: list[StationSummary], now: datetime, settings: Settings
) -> IntelObserved:
    if not nearby:
        return IntelObserved(
            station=None,
            latest=None,
            history=[],
            distance_km=None,
            stale=False,
            incomplete=True,
            note="No stored station within 100 km. Current conditions are modeled output, not a station measurement.",
        )
    nearest = nearby[0]
    selected = next(
        (station for station in nearby if station.latest_observation is not None),
        nearest,
    )
    history = _station_history(connection, selected.id, now)
    note = None
    if selected.latest_observation is None:
        note = "The nearest station has no stored observation."
    elif selected.id != nearest.id:
        note = (
            "The nearest station has no stored observation; using the nearest "
            f"station with data, {selected.distance_km:.0f} km away."
        )
    elif selected.stale:
        note = "The nearest station observation is older than its expected cadence."
    elif selected.distance_km is not None and selected.distance_km > 40:
        note = f"The nearest station is {selected.distance_km:.0f} km away; local conditions may differ."
    return IntelObserved(
        station=selected,
        latest=selected.latest_observation,
        history=history,
        distance_km=selected.distance_km,
        stale=selected.stale,
        incomplete=selected.incomplete,
        note=note,
    )


def _intel_caveats(
    hourly: IntelSeries | None,
    daily: IntelSeries | None,
    observed: IntelObserved,
    alerts_found: bool,
) -> list[str]:
    caveats = [
        "Measured observations and modeled forecast values are separate sources; they are never merged into one station record."
    ]
    if hourly is None or not hourly.items:
        caveats.append("No stored hourly forecast is available for this location.")
    if daily is None or not daily.items:
        caveats.append("No stored daily forecast is available for this location.")
    if observed.station is None:
        caveats.append(
            "No measured station is within 100 km, so only modeled conditions are shown."
        )
    if not alerts_found:
        caveats.append(
            "No active stored NWS alert intersects this point. Alert coverage is limited to the configured U.S. scope."
        )
    return caveats


def _location_intel(
    connection, location, now: datetime, settings: Settings
) -> LocationIntel:
    zones = [
        zone
        for zone in (
            location["nws_forecast_zone"],
            location["nws_county_zone"],
            location["nws_fire_weather_zone"],
        )
        if zone
    ]
    nearby = _nearby_stations(
        connection,
        float(location["latitude"]),
        float(location["longitude"]),
        now,
        settings,
    )
    hourly = None
    daily = None
    for provider in ("open_meteo", "nws"):
        hourly = _stored_series(
            connection,
            _latest_run(connection, location["id"], provider, "hourly"),
            now,
            "hourly",
            location["timezone"],
        )
        if hourly is not None and hourly.items:
            break
    for provider in ("open_meteo", "nws"):
        daily = _stored_series(
            connection,
            _latest_run(connection, location["id"], provider, "daily"),
            now,
            "daily",
            location["timezone"],
        )
        if daily is not None and daily.items:
            break
    observed = _observed_block(connection, nearby, now, settings)
    intel_alerts = _point_alerts(
        connection,
        float(location["latitude"]),
        float(location["longitude"]),
        zones,
        now,
    )
    issues = _forecast_issues(connection, now, settings)
    has_series = bool(
        (hourly is not None and hourly.items) or (daily is not None and daily.items)
    )
    return LocationIntel(
        generated_at=now,
        state=(
            "ok"
            if has_series and not issues
            else ("degraded" if has_series else "unavailable")
        ),
        place=IntelPlace(
            kind="location",
            name=location["name"],
            latitude=float(location["latitude"]),
            longitude=float(location["longitude"]),
            timezone=location["timezone"],
            slug=location["slug"],
        ),
        observed=observed,
        modeled=_modeled_current(hourly, now),
        hourly=hourly,
        daily=daily,
        alerts=intel_alerts,
        nearby=nearby,
        sources=[notice("open_meteo"), notice("nws")],
        issues=issues,
        caveats=_intel_caveats(hourly, daily, observed, bool(intel_alerts)),
    )


def _point_intel(
    connection,
    point: intel.PointForecast,
    name: str,
    now: datetime,
    settings: Settings,
) -> LocationIntel:
    hourly_items = [
        _intel_value(item)
        for item in point.hourly
        if now - timedelta(hours=1) <= item.valid_at <= now + timedelta(hours=48)
    ][:72]
    daily_items = [
        _intel_value(item)
        for item in point.daily
        if now - timedelta(hours=36) <= item.valid_at <= now + timedelta(days=8)
    ][:9]
    hourly = IntelSeries(
        provider="open_meteo",
        product="hourly",
        model=point.model,
        issued_at=None,
        recorded_at=point.fetched_at,
        fetched_at=point.fetched_at,
        age_seconds=0.0,
        timezone=point.timezone,
        items=hourly_items,
    )
    daily = IntelSeries(
        provider="open_meteo",
        product="daily",
        model=point.model,
        issued_at=None,
        recorded_at=point.fetched_at,
        fetched_at=point.fetched_at,
        age_seconds=0.0,
        timezone=point.timezone,
        items=daily_items,
    )
    nearby = _nearby_stations(
        connection, point.latitude, point.longitude, now, settings
    )
    observed = _observed_block(connection, nearby, now, settings)
    intel_alerts = _point_alerts(connection, point.latitude, point.longitude, [], now)
    issues = _forecast_issues(connection, now, settings)
    return LocationIntel(
        generated_at=now,
        state="ok" if hourly_items else "unavailable",
        place=IntelPlace(
            kind="point",
            name=name,
            latitude=point.latitude,
            longitude=point.longitude,
            timezone=point.timezone,
            timezone_label=point.timezone_abbreviation,
        ),
        observed=observed,
        modeled=_modeled_current(hourly, now),
        hourly=hourly,
        daily=daily,
        alerts=intel_alerts,
        nearby=nearby,
        sources=[notice("open_meteo"), notice("nws")],
        issues=issues,
        caveats=_intel_caveats(hourly, daily, observed, bool(intel_alerts)),
    )


def _slugify(name: str) -> str:
    raw = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if len(raw) > 24:
        raw = raw[:24].rstrip("-")
        if "-" in raw:
            raw = raw.rsplit("-", 1)[0].rstrip("-")
    base = raw or "location"
    if not base[0].isalpha():
        base = f"loc-{base}"[:32]
    return base


def _one_location(connection, slug: str) -> LocationSummary | None:
    row = (
        connection.execute(
            select(
                locations,
                func.ST_X(locations.c.location).label("longitude"),
                func.ST_Y(locations.c.location).label("latitude"),
            ).where(locations.c.slug == slug)
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return None
    return LocationSummary(
        slug=row["slug"],
        name=row["name"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        timezone=row["timezone"],
        priority=row["priority"],
        enabled=row["enabled"],
        origin=row["origin"],
        nws_grid_id=row["nws_grid_id"],
        nws_grid_x=row["nws_grid_x"],
        nws_grid_y=row["nws_grid_y"],
        nws_forecast_zone=row["nws_forecast_zone"],
        nws_county_zone=row["nws_county_zone"],
        nws_fire_weather_zone=row["nws_fire_weather_zone"],
        nws_radar_station=row["nws_radar_station"],
        grid_resolved_at=row["grid_resolved_at"],
        last_attempt_at=row["last_attempt_at"],
        last_success_at=row["last_success_at"],
        last_error=row["last_error"],
        consecutive_failures=row["consecutive_failures"],
        forecasts={},
    )


@router.get("/geocode", response_model=GeocodeResponse)
def geocode(
    request: Request,
    response: Response,
    q: Annotated[str, Query(min_length=2, max_length=96)],
    limit: Annotated[int, Query(ge=1, le=10)] = 6,
) -> GeocodeResponse:
    settings = _settings(request)
    try:
        result = intel.geocode(
            q,
            limit,
            user_agent=settings.storm_user_agent,
            timeout=min(settings.storm_timeout_seconds, 8.0),
        )
    except intel.IntelUnavailable as error:
        if error.code in {
            "rate_limited",
            "budget_exhausted",
            "cooldown",
            "busy",
        } or error.code.startswith("http_429"):
            raise HTTPException(
                429,
                "Geocoding is temporarily rate limited",
                headers={"Retry-After": "30"},
            ) from error
        raise HTTPException(503, "Geocoding unavailable") from error
    response.headers["Cache-Control"] = "private, max-age=3600"
    return GeocodeResponse(
        query=result.query,
        generated_at=datetime.now(UTC),
        items=[
            GeocodeItem(
                id=item.identifier,
                name=item.name,
                admin1=item.admin1,
                country=item.country,
                country_code=item.country_code,
                latitude=item.latitude,
                longitude=item.longitude,
                timezone=item.timezone,
                population=item.population,
            )
            for item in result.items
        ],
        cached=result.cached,
        source=notice("geocoding"),
    )


@router.get("/point", response_model=LocationIntel)
def point_intel(
    request: Request,
    response: Response,
    latitude: Annotated[float, Query(ge=-90, le=90, allow_inf_nan=False)],
    longitude: Annotated[float, Query(ge=-180, le=180, allow_inf_nan=False)],
    timezone: Annotated[
        str, Query(pattern=r"^(auto|[A-Za-z][A-Za-z0-9_+\-/]{0,63})$")
    ] = "auto",
    name: Annotated[str, Query(max_length=120)] | None = None,
) -> LocationIntel:
    settings = _settings(request)
    try:
        point = intel.point_forecast(
            latitude,
            longitude,
            timezone=timezone,
            model=settings.storm_open_meteo_model,
            user_agent=settings.storm_user_agent,
            timeout=min(settings.storm_timeout_seconds, 8.0),
        )
    except intel.IntelUnavailable as error:
        if error.code in {
            "rate_limited",
            "budget_exhausted",
            "cooldown",
            "busy",
        } or error.code.startswith("http_429"):
            raise HTTPException(
                429,
                "Point forecast is temporarily rate limited",
                headers={"Retry-After": "30"},
            ) from error
        raise HTTPException(503, "Point forecast unavailable") from error
    with request.app.state.engine.connect() as connection:
        now = _now(connection)
        payload = _point_intel(
            connection, point, (name or "Map point").strip()[:120], now, settings
        )
    response.headers["Cache-Control"] = "private, max-age=300"
    return payload


@router.get("/locations/summaries", response_model=LocationComparisons)
def location_comparisons(connection: Database, request: Request) -> LocationComparisons:
    settings = _settings(request)
    now = _now(connection)
    rows = list(
        connection.execute(
            select(
                locations,
                func.ST_X(locations.c.location).label("longitude"),
                func.ST_Y(locations.c.location).label("latitude"),
            )
            .where(locations.c.enabled.is_(True))
            .order_by(locations.c.priority, locations.c.slug)
        ).mappings()
    )
    items: list[LocationComparison] = []
    for row in rows:
        nearby = _nearby_stations(
            connection,
            float(row["latitude"]),
            float(row["longitude"]),
            now,
            settings,
        )
        hourly = _stored_series(
            connection,
            _latest_run(connection, row["id"], "open_meteo", "hourly"),
            now,
            "hourly",
            row["timezone"],
        )
        daily = _stored_series(
            connection,
            _latest_run(connection, row["id"], "open_meteo", "daily"),
            now,
            "daily",
            row["timezone"],
        )
        modeled = _modeled_current(hourly, now)
        today = daily.items[0] if daily is not None and daily.items else None
        nearest = next(
            (station for station in nearby if station.latest_observation is not None),
            nearby[0] if nearby else None,
        )
        zones = [
            zone
            for zone in (
                row["nws_forecast_zone"],
                row["nws_county_zone"],
                row["nws_fire_weather_zone"],
            )
            if zone
        ]
        alert_count = len(
            _point_alerts(
                connection,
                float(row["latitude"]),
                float(row["longitude"]),
                zones,
                now,
                limit=10,
            )
        )
        items.append(
            LocationComparison(
                slug=row["slug"],
                name=row["name"],
                latitude=float(row["latitude"]),
                longitude=float(row["longitude"]),
                timezone=row["timezone"],
                priority=row["priority"],
                origin=row["origin"],
                enabled=row["enabled"],
                observed_temperature_c=(
                    nearest.latest_observation.temperature_c
                    if nearest is not None and nearest.latest_observation
                    else None
                ),
                observed_text=(
                    nearest.latest_observation.text_description
                    if nearest is not None and nearest.latest_observation
                    else None
                ),
                observed_at=(
                    nearest.latest_observation.observed_at
                    if nearest is not None and nearest.latest_observation
                    else None
                ),
                observed_age_seconds=(
                    nearest.observation_age_seconds if nearest is not None else None
                ),
                observed_stale=nearest.stale if nearest is not None else False,
                station_identifier=(
                    nearest.station_identifier if nearest is not None else None
                ),
                station_name=nearest.name if nearest is not None else None,
                station_distance_km=(nearest.distance_km if nearest else None),
                modeled_temperature_c=(
                    modeled.value.temperature_c if modeled is not None else None
                ),
                modeled_apparent_temperature_c=(
                    modeled.value.apparent_temperature_c
                    if modeled is not None
                    else None
                ),
                modeled_weather_code=(
                    modeled.value.weather_code if modeled is not None else None
                ),
                modeled_at=modeled.valid_at if modeled is not None else None,
                modeled_provider=modeled.provider if modeled is not None else None,
                today_min_c=today.temperature_min_c if today is not None else None,
                today_max_c=today.temperature_max_c if today is not None else None,
                today_precipitation_probability_pct=(
                    today.precipitation_probability_pct if today is not None else None
                ),
                today_weather_code=(today.weather_code if today is not None else None),
                today_provider=daily.provider if daily is not None else None,
                alerts_active=alert_count,
                state=(
                    "ok" if modeled is not None or today is not None else "degraded"
                ),
            )
        )
    issues = _forecast_issues(connection, now, settings)
    return LocationComparisons(
        generated_at=now,
        state=(
            "ok" if items and not issues else ("degraded" if items else "unavailable")
        ),
        items=items,
        sources=[notice("open_meteo"), notice("nws")],
        issues=issues,
    )


@router.get("/locations/{slug}/summary", response_model=LocationIntel)
def location_intel(
    slug: Annotated[str, Path(pattern=r"^[a-z][a-z0-9-]{0,31}$")],
    connection: Database,
    request: Request,
    response: Response,
) -> LocationIntel:
    settings = _settings(request)
    now = _now(connection)
    location = (
        connection.execute(
            select(
                locations,
                func.ST_X(locations.c.location).label("longitude"),
                func.ST_Y(locations.c.location).label("latitude"),
            ).where(locations.c.slug == slug)
        )
        .mappings()
        .one_or_none()
    )
    if location is None:
        raise HTTPException(404, "Forecast location not found")
    response.headers["Cache-Control"] = "private, max-age=60"
    return _location_intel(connection, location, now, settings)


@router.post("/locations", response_model=LocationSummary, status_code=201)
def create_location(payload: SavedLocationCreate, request: Request) -> LocationSummary:
    settings = _settings(request)
    with request.app.state.engine.begin() as connection:
        now = _now(connection)
        user_count = connection.execute(
            select(func.count())
            .select_from(locations)
            .where(locations.c.origin == "user")
        ).scalar_one()
        if user_count >= settings.storm_saved_location_limit:
            raise HTTPException(409, "Saved location limit reached")
        existing = set(connection.execute(select(locations.c.slug)).scalars())
        base = _slugify(payload.name)
        slug = base
        suffix = 2
        while slug in existing:
            tail = f"-{suffix}"
            slug = f"{base[: 32 - len(tail)]}{tail}"
            suffix += 1
        priority = (
            connection.execute(select(func.max(locations.c.priority))).scalar_one() or 0
        ) + 10
        connection.execute(
            insert(locations).values(
                slug=slug,
                name=payload.name,
                location=func.ST_SetSRID(
                    func.ST_MakePoint(payload.longitude, payload.latitude), 4326
                ),
                timezone=payload.timezone,
                priority=priority,
                enabled=True,
                origin="user",
                consecutive_failures=0,
                created_at=now,
                updated_at=now,
            )
        )
        created = _one_location(connection, slug)
    if created is None:
        raise HTTPException(503, "Saved location could not be stored")
    return created


@router.patch("/locations/{slug}", status_code=204)
def update_location(
    slug: Annotated[str, Path(pattern=r"^[a-z][a-z0-9-]{0,31}$")],
    payload: SavedLocationUpdate,
    request: Request,
) -> Response:
    values = {
        key: value
        for key, value in (
            ("name", payload.name),
            ("enabled", payload.enabled),
            ("priority", payload.priority),
        )
        if value is not None
    }
    if not values:
        raise HTTPException(422, "No saved location fields to update")
    with request.app.state.engine.begin() as connection:
        now = _now(connection)
        row = (
            connection.execute(
                select(locations.c.id, locations.c.origin).where(
                    locations.c.slug == slug
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Saved location not found")
        if row["origin"] != "user":
            raise HTTPException(409, "Built-in locations are managed by configuration")
        connection.execute(
            update(locations)
            .where(locations.c.slug == slug)
            .values(**values, updated_at=now)
        )
    return Response(status_code=204)


@router.put("/locations/order", status_code=204)
def reorder_locations(payload: SavedLocationOrder, request: Request) -> Response:
    if len(set(payload.slugs)) != len(payload.slugs):
        raise HTTPException(422, "Saved location order contains duplicates")
    with request.app.state.engine.begin() as connection:
        now = _now(connection)
        known = set(
            connection.execute(
                select(locations.c.slug).where(locations.c.slug.in_(payload.slugs))
            ).scalars()
        )
        if known != set(payload.slugs):
            raise HTTPException(422, "Saved location order contains an unknown slug")
        for index, slug in enumerate(payload.slugs):
            connection.execute(
                update(locations)
                .where(locations.c.slug == slug)
                .values(priority=index * 10, updated_at=now)
            )
    return Response(status_code=204)


@router.delete("/locations/{slug}", status_code=204)
def delete_location(
    slug: Annotated[str, Path(pattern=r"^[a-z][a-z0-9-]{0,31}$")],
    request: Request,
) -> Response:
    with request.app.state.engine.begin() as connection:
        row = (
            connection.execute(
                select(locations.c.origin).where(locations.c.slug == slug)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Saved location not found")
        if row["origin"] != "user":
            raise HTTPException(409, "Built-in locations are managed by configuration")
        connection.execute(delete(locations).where(locations.c.slug == slug))
    return Response(status_code=204)


@router.get("/radar/frames", response_model=RasterFramesResponse)
def radar_frames(
    filters: Annotated[RasterFilters, Query()],
    connection: Database,
    request: Request,
) -> RasterFramesResponse:
    settings = _settings(request)
    now = _now(connection)
    product_query = select(raster_products).order_by(
        raster_products.c.provider, raster_products.c.product
    )
    if filters.provider:
        product_query = product_query.where(
            raster_products.c.provider == filters.provider
        )
    if filters.product:
        product_query = product_query.where(
            raster_products.c.product == filters.product
        )
    products = list(connection.execute(product_query).mappings())
    product_keys = [(row["provider"], row["product"]) for row in products]
    frame_query = select(
        raster_frames,
        func.row_number()
        .over(
            partition_by=(raster_frames.c.provider, raster_frames.c.product),
            order_by=raster_frames.c.frame_time.desc(),
        )
        .label("frame_rank"),
        func.count()
        .over(partition_by=(raster_frames.c.provider, raster_frames.c.product))
        .label("window_count"),
    ).where(raster_frames.c.frame_time >= now - timedelta(hours=filters.hours))
    if filters.provider:
        frame_query = frame_query.where(raster_frames.c.provider == filters.provider)
    if filters.product:
        frame_query = frame_query.where(raster_frames.c.product == filters.product)
    if filters.bbox:
        frame_query = frame_query.where(_coverage_overlaps(filters))
    ranked_frames = frame_query.subquery()
    frames = list(
        connection.execute(
            select(ranked_frames)
            .where(ranked_frames.c.frame_rank <= filters.limit)
            .order_by(
                ranked_frames.c.provider,
                ranked_frames.c.product,
                ranked_frames.c.frame_time.desc(),
            )
        ).mappings()
    )
    stats = {
        (row["provider"], row["product"]): row
        for row in connection.execute(
            select(
                raster_frames.c.provider,
                raster_frames.c.product,
                func.count().label("frame_count"),
                func.max(raster_frames.c.frame_time).label("newest_frame_at"),
            ).group_by(raster_frames.c.provider, raster_frames.c.product)
        ).mappings()
        if (row["provider"], row["product"]) in product_keys
    }
    product_items = []
    for row in products:
        key = (row["provider"], row["product"])
        coverage = (
            {
                "west": row["coverage_min_lon"],
                "south": row["coverage_min_lat"],
                "east": row["coverage_max_lon"],
                "north": row["coverage_max_lat"],
            }
            if row["coverage_min_lon"] is not None
            and row["coverage_min_lat"] is not None
            and row["coverage_max_lon"] is not None
            and row["coverage_max_lat"] is not None
            else None
        )
        product_items.append(
            RasterProductOut(
                provider=row["provider"],
                product=row["product"],
                title=row["title"],
                description=row["description"],
                crs=row["crs"],
                image_format=row["image_format"],
                temporal_support=row["temporal_support"],
                attribution=row["attribution"],
                license_name=row["license_name"],
                license_url=row["license_url"],
                homepage=row["homepage"],
                coverage=coverage,
                url_template=row["url_template"],
                enabled=row["enabled"],
                frame_count=stats[key]["frame_count"] if key in stats else 0,
                newest_frame_at=(
                    stats[key]["newest_frame_at"] if key in stats else None
                ),
            )
        )
    health_rows = _health_rows(connection, ["nowcoast", "iem"])
    issues = _issues(health_rows, now, settings)
    return RasterFramesResponse(
        generated_at=now,
        state=_data_state(health_rows, issues, len(products)),
        products=product_items,
        frames=[
            RasterFrameOut(
                provider=row["provider"],
                product=row["product"],
                frame_time=row["frame_time"],
                frame_time_source=row["frame_time_source"],
                crs=row["crs"],
                image_format=row["image_format"],
                url=row["url"],
                attribution=row["attribution"],
                age_seconds=(now - row["frame_time"]).total_seconds(),
            )
            for row in frames
        ],
        truncated=any(row["window_count"] > filters.limit for row in frames),
        sources=[notice("nowcoast"), notice("iem")],
        issues=issues,
    )


@router.get(
    "/radar/tiles/{provider}/{product}/{z}/{x}/{y}.png",
    response_class=Response,
    responses={
        404: {"description": "Unknown stored radar frame"},
        422: {"description": "Invalid tile coordinates"},
        503: {"description": "Radar imagery temporarily unavailable"},
    },
)
def radar_tile(
    request: Request,
    provider: Literal["nowcoast", "iem"],
    product: Annotated[str, Path(pattern=r"^[a-z0-9_]{1,64}$")],
    z: Annotated[int, Path(ge=0, le=tiles.MAX_ZOOM)],
    x: Annotated[int, Path(ge=0)],
    y: Annotated[int, Path(ge=0)],
    time: Annotated[datetime, Query(description="Provider frame timestamp")],
) -> Response:
    """Serve one 256px tile for an archived radar frame.

    Tiles are the one high-volume STORM route. The frame lookup uses a
    short-lived connection that is released before the upstream fetch, because
    holding a pooled request connection through a slow provider call would
    exhaust the API pool while MapLibre loads a frame. Only stored frames can
    be requested, so the URL space cannot reach an arbitrary provider layer.
    """
    if x >= 2**z or y >= 2**z:
        raise HTTPException(status_code=422, detail="Tile coordinates out of range")
    if time.tzinfo is None or time.utcoffset() is None:
        raise HTTPException(
            status_code=422, detail="Timestamp must include a timezone offset"
        )
    key = tiles.cache_key(provider, product, time, z, x, y)
    hit = tiles.cached(key)
    if hit is None:
        try:
            with request.app.state.engine.connect() as connection:
                frame = (
                    connection.execute(
                        select(raster_frames.c.frame_time, raster_frames.c.url).where(
                            raster_frames.c.provider == provider,
                            raster_frames.c.product == product,
                            raster_frames.c.frame_time == time,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
        except SQLAlchemyError as error:
            raise HTTPException(
                status_code=503, detail="Radar storage is unavailable"
            ) from error
        if frame is None:
            raise HTTPException(status_code=404, detail="Unknown radar frame")
        try:
            hit = tiles.fetch_tile(
                key,
                provider=provider,
                product=product,
                frame_url=frame["url"],
                frame_time=frame["frame_time"],
                z=z,
                x=x,
                y=y,
                user_agent=_settings(request).storm_user_agent,
                timeout=_settings(request).storm_timeout_seconds,
            )
        except tiles.TileUnavailable as error:
            raise _provider_http_error(error, "Radar imagery unavailable") from error
    return Response(
        content=hit.body,
        media_type="image/png",
        headers={
            "Cache-Control": "public, max-age=86400, immutable",
            "X-Radar-Frame": time.astimezone(UTC).isoformat(),
        },
    )


@router.get("/atmosphere/layers", response_model=atmosphere.AtmosphereLayersResponse)
def atmosphere_layers(request: Request) -> atmosphere.AtmosphereLayersResponse:
    """Publish the shared atmospheric layer registry.

    Loading and freshness are runtime states on the field and satellite
    responses; this registry describes the available products, not a claim that
    every upstream provider is currently healthy.
    """
    settings = _settings(request)
    response = atmosphere.layer_registry()
    if not settings.storm_atmosphere_enabled:
        return response.model_copy(update={"state": "unavailable"})
    return response


@router.get("/atmosphere/field", response_model=atmosphere.AtmosphereField)
def atmosphere_field(
    filters: Annotated[AtmosphereFieldQuery, Query()],
    request: Request,
) -> atmosphere.AtmosphereField:
    """Return one bounded sampled ECMWF field with 24 hourly valid times."""
    settings = _settings(request)
    if not settings.storm_atmosphere_enabled:
        raise HTTPException(status_code=503, detail="Atmospheric layers are disabled")
    bbox = atmosphere.parse_bbox(filters.bbox)
    try:
        return atmosphere.fetch_field(bbox, filters.quality, settings=settings)
    except atmosphere.AtmosphereUnavailable as error:
        raise _provider_http_error(
            error, f"Atmospheric field unavailable ({error.code})"
        ) from error


@router.get("/atmosphere/satellite", response_model=atmosphere.SatelliteResponse)
def atmosphere_satellite(request: Request) -> atmosphere.SatelliteResponse:
    """Return verified GOES-East products and their actual latest timestamps."""
    settings = _settings(request)
    if not settings.storm_atmosphere_enabled:
        raise HTTPException(status_code=503, detail="Atmospheric layers are disabled")
    try:
        return atmosphere.fetch_satellite(settings=settings)
    except atmosphere.AtmosphereUnavailable as error:
        raise _provider_http_error(error, "Satellite metadata unavailable") from error


@router.get(
    "/atmosphere/satellite/tiles/{product}/{time}/{z}/{x}/{y}.png",
    response_class=Response,
    responses={
        404: {"description": "Unknown satellite product"},
        422: {"description": "Invalid tile or timestamp"},
        503: {"description": "Satellite imagery temporarily unavailable"},
    },
)
def atmosphere_satellite_tile(
    request: Request,
    product: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    time: Annotated[str, Path(max_length=32)],
    z: Annotated[int, Path(ge=0, le=7)],
    x: Annotated[int, Path(ge=0)],
    y: Annotated[int, Path(ge=0)],
) -> Response:
    """Proxy one allowlisted GOES-East GIBS tile."""
    settings = _settings(request)
    if not settings.storm_atmosphere_enabled:
        raise HTTPException(status_code=503, detail="Atmospheric layers are disabled")
    parsed = atmosphere.parse_time(time)
    if parsed is None:
        raise HTTPException(status_code=422, detail="Invalid satellite timestamp")
    try:
        hit = atmosphere.satellite_tile(product, parsed, z, x, y, settings=settings)
    except atmosphere.AtmosphereUnavailable as error:
        if error.code == "unknown_satellite_product":
            raise HTTPException(
                status_code=404, detail="Unknown satellite product"
            ) from error
        if error.code in {
            "invalid_zoom",
            "invalid_tile",
            "invalid_satellite_time",
            "future_satellite_time",
            "satellite_time_too_old",
        }:
            raise HTTPException(
                status_code=422,
                detail="Satellite timestamp is outside the available window",
            ) from error
        raise _provider_http_error(error, "Satellite imagery unavailable") from error
    return Response(
        content=hit.body,
        media_type="image/png",
        headers={
            "Cache-Control": "public, max-age=86400, immutable",
            "X-Satellite-Time": parsed.astimezone(UTC).isoformat(),
        },
    )


@router.get("/layers", response_model=LayersResponse)
def storm_layers(connection: Database, request: Request) -> LayersResponse:
    settings = _settings(request)
    now = _now(connection)
    station_count = connection.execute(
        select(func.count()).select_from(stations)
    ).scalar_one()
    station_extent = connection.execute(
        select(
            func.min(func.ST_X(stations.c.location)),
            func.min(func.ST_Y(stations.c.location)),
            func.max(func.ST_X(stations.c.location)),
            func.max(func.ST_Y(stations.c.location)),
        )
    ).one()
    alert_count = connection.execute(
        select(func.count()).select_from(alerts).where(_active_clause(now))
    ).scalar_one()
    raster_count = connection.execute(
        select(func.count()).select_from(raster_products)
    ).scalar_one()
    location_count = connection.execute(
        select(func.count()).select_from(locations)
    ).scalar_one()
    health_rows = _health_rows(connection)
    issues = _issues(health_rows, now, settings)
    records = station_count + alert_count + raster_count + location_count
    coverage = (
        {
            "west": station_extent[0],
            "south": station_extent[1],
            "east": station_extent[2],
            "north": station_extent[3],
        }
        if station_extent[0] is not None
        else None
    )
    items = [
        LayerOut(
            id="storm.stations",
            name="Weather station observations",
            kind="point",
            geometry_type="Point",
            api_path="/api/storm/stations",
            provider="nws",
            attribution=NOTICES["nws"].attribution,
            available=station_count > 0,
            record_count=station_count,
            coverage=coverage,
            caveat="Measured station observations, not model output.",
        ),
        LayerOut(
            id="storm.alerts",
            name="Official weather alerts",
            kind="polygon",
            geometry_type="MultiPolygon",
            api_path="/api/storm/alerts",
            provider="nws",
            attribution=NOTICES["nws"].attribution,
            available=alert_count > 0,
            record_count=alert_count,
            coverage=None,
            caveat="Only alerts with provider polygon geometry can be drawn.",
        ),
        LayerOut(
            id="storm.forecast.locations",
            name="Forecast locations",
            kind="point",
            geometry_type="Point",
            api_path="/api/storm/locations",
            provider="nws",
            attribution=NOTICES["nws"].attribution,
            available=location_count > 0,
            record_count=location_count,
            coverage=None,
            caveat="Configured saved locations with stored model forecasts.",
        ),
        LayerOut(
            id="storm.radar.nowcoast",
            name="Radar frames (nowCOAST)",
            kind="raster",
            geometry_type="Raster",
            api_path="/api/storm/radar/frames?provider=nowcoast",
            provider="nowcoast",
            attribution=NOTICES["nowcoast"].attribution,
            available=raster_count > 0,
            record_count=raster_count,
            coverage=None,
            caveat="Provider radar frames are served through the bounded local tile proxy.",
        ),
        LayerOut(
            id="storm.radar.iem",
            name="Radar frames (IEM)",
            kind="raster",
            geometry_type="Raster",
            api_path="/api/storm/radar/frames?provider=iem",
            provider="iem",
            attribution=NOTICES["iem"].attribution,
            available=raster_count > 0,
            record_count=raster_count,
            coverage=None,
            caveat="Provider radar frames are served through the bounded local tile proxy.",
        ),
    ]
    return LayersResponse(
        generated_at=now,
        state=_data_state(health_rows, issues, records),
        items=items,
        sources=[
            notice(provider)
            for provider in ("nws", "open_meteo", "nowcoast", "iem", "nasa_gibs")
        ],
        issues=issues,
    )
