"""Read-only cross-module weather integration.

The routes in this module compose stored STORM, SKYLINE and airport records.
They never call an upstream provider and never write to the archive. Every
response keeps observation, forecast and archive timestamps separate.
"""

import math
from datetime import datetime, timedelta
from statistics import fmean
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from geoalchemy2 import Geography
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, cast, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on

from app.api_queries import Database, bounds, intersects_bounds
from app.aviation.api import (
    AirportWeatherOut,
    ForecastOut,
    _forecast_out,
    _latest_taf,
    _latest_weather,
    _weather_out,
)
from app.aviation.models import Airport
from app.collectors.skyline import current_time, positions
from app.config import Settings
from app.skyline import position_columns
from app.storm.alerts import SAFETY_NOTICE, alert_kind
from app.storm.api import (
    AlertSummary,
    LocationComparison,
    ProviderStatus,
    StationSummary,
    _alert_state,
    _alert_summary,
    _latest_run,
    _modeled_current,
    _nearby_stations,
    _stored_series,
    location_comparisons,
    notice,
    storm_status,
)
from app.storm.collector import (
    alerts,
    geometries,
    locations,
    observations,
    raster_frames,
    raster_products,
    stations,
)
from app.storm.contracts import Coverage, TimestampedMapLayer

router = APIRouter(prefix="/api/storm", tags=["STORM cross-module intelligence"])
AIRPORT_ATTRIBUTION = "Aviation weather from the NOAA Aviation Weather Center data API"
AIRCRAFT_ATTRIBUTION = "Aircraft data from adsb.lol, available under ODbL 1.0"
ALTITUDE_NOTE = (
    "Stored aviation observations report position, altitude, ground speed and "
    "track. NEXUS does not retrieve temperature, wind or turbulence at aircraft "
    "altitude, so none is inferred."
)
SURFACE_NOTE = (
    "Surface station observations and model forecasts describe near-surface "
    "conditions at a point or station. They do not describe conditions at the "
    "aircraft's altitude."
)
RADAR_NOTE = (
    "Archived reflectivity is a near-surface radar product. Two-dimensional "
    "overlap with a track does not establish that an aircraft encountered a "
    "storm, and NEXUS does not infer avoidance, turbulence or pilot intent."
)
AIRPORT_FORECAST_NOTE = (
    "The stored location forecast is a general surface model or NWS forecast. "
    "It is not official aviation weather; use the METAR and TAF sections for "
    "aviation decisions."
)
ALERT_NOTE = (
    "Official alert geometry is checked directly. Alerts without usable "
    "geometry cannot be assigned to this location and are reported separately."
)


class AircraftWeatherContext(BaseModel):
    identifier: str
    callsign: str | None
    aircraft_type: str | None
    latitude: float
    longitude: float
    observed_at: datetime
    collected_at: datetime
    age_seconds: float
    stale: bool
    on_ground: bool | None
    barometric_altitude_m: float | None
    geometric_altitude_m: float | None
    ground_speed_mps: float | None
    ground_track_deg: float | None


class TrailPoint(BaseModel):
    observed_at: datetime
    longitude: float
    latitude: float
    barometric_altitude_m: float | None
    ground_speed_mps: float | None
    on_ground: bool | None


class TrailContext(BaseModel):
    hours: int
    count: int
    truncated: bool
    points: list[TrailPoint]


class AirportWeatherContext(BaseModel):
    icao: str
    name: str
    municipality: str | None
    latitude: float
    longitude: float
    elevation_m: float | None
    distance_km: float
    weather: AirportWeatherOut | None
    forecast: ForecastOut | None
    weather_age_seconds: int | None
    forecast_status: str | None


class AircraftAirportSection(BaseModel):
    items: list[AirportWeatherContext]
    radius_km: float
    attribution: str


class AircraftAlertSection(BaseModel):
    items: list[AlertSummary]
    radius_km: float
    intersecting_count: int
    nearby_count: int
    geometry_unavailable_count: int
    method: str


class SurfaceStationSection(BaseModel):
    station: StationSummary | None
    radius_km: float
    note: str


class SurfaceForecastSection(BaseModel):
    location_slug: str | None
    location_name: str | None
    distance_km: float | None
    timezone: str | None
    provider: str | None
    valid_at: datetime | None
    temperature_c: float | None
    apparent_temperature_c: float | None
    wind_speed_kmh: float | None
    wind_gust_kmh: float | None
    precipitation_mm: float | None
    precipitation_probability_pct: float | None
    weather_code: int | None
    note: str


class RadarProductContext(BaseModel):
    provider: str
    product: str
    title: str
    frame_time: datetime
    attribution: str


class RadarSection(BaseModel):
    available: bool
    latest_frame_at: datetime | None
    products: list[RadarProductContext]
    note: str


class AircraftContextResponse(BaseModel):
    generated_at: datetime
    state: Literal["ok", "degraded", "unavailable"]
    aircraft: AircraftWeatherContext
    trail: TrailContext
    alerts: AircraftAlertSection
    airports: AircraftAirportSection
    surface_observation: SurfaceStationSection
    surface_forecast: SurfaceForecastSection
    radar: RadarSection
    altitude_note: str
    caveats: list[str]
    safety_notice: str = SAFETY_NOTICE
    attribution: str


class OfficialAviationSection(BaseModel):
    metar: AirportWeatherOut | None
    taf: ForecastOut | None
    attribution: str
    note: str


class AirportContextResponse(BaseModel):
    generated_at: datetime
    state: Literal["ok", "degraded", "unavailable"]
    airport: AirportWeatherContext
    official_aviation: OfficialAviationSection
    alerts: AircraftAlertSection
    station: SurfaceStationSection
    forecast: SurfaceForecastSection
    radar: RadarSection
    storm_href: str
    skyline_href: str
    caveats: list[str]
    safety_notice: str = SAFETY_NOTICE


class CountItem(BaseModel):
    label: str
    count: int


class Distribution(BaseModel):
    unit: str
    sample_count: int
    minimum: float | None
    maximum: float | None
    mean: float | None
    p10: float | None
    p50: float | None
    p90: float | None
    bins: list[CountItem]


class PressurePoint(BaseModel):
    hour: datetime
    mean_hpa: float
    sample_count: int


class StationAnalytics(BaseModel):
    stations_in_region: int
    reporting_stations: int
    latest_observation_at: datetime | None
    temperature: Distribution | None
    wind_speed: Distribution | None
    pressure_trend: list[PressurePoint]
    method: str
    note: str


class ForecastSummary(BaseModel):
    slug: str
    name: str
    latitude: float
    longitude: float
    timezone: str
    station_identifier: str | None
    station_distance_km: float | None
    observed_temperature_c: float | None
    observed_at: datetime | None
    modeled_temperature_c: float | None
    modeled_at: datetime | None
    modeled_provider: str | None
    today_min_c: float | None
    today_max_c: float | None
    today_precipitation_probability_pct: float | None
    alerts_active: int
    state: str


class RecentAlert(BaseModel):
    id: int
    event: str
    headline: str | None
    severity: str | None
    kind: str
    sent_at: datetime | None
    expires_at: datetime | None
    state: str
    geometry_quality: str | None
    source_url: str | None


class RegionAnalyticsResponse(BaseModel):
    generated_at: datetime
    state: Literal["ok", "degraded", "unavailable"]
    region: Coverage
    window: dict
    method: str
    alerts: dict
    stations: StationAnalytics
    forecasts: list[ForecastSummary]
    saved_locations: list[LocationComparison]
    recent_alerts: list[RecentAlert]
    alerts_without_geometry_in_scope: int
    sources: list[dict]
    issues: list[dict]
    caveats: list[str]


class OverviewAlert(BaseModel):
    id: int
    event: str
    headline: str | None
    severity: str | None
    kind: str
    sent_at: datetime | None
    expires_at: datetime | None
    geometry_quality: str | None
    source_url: str | None


class OverviewSavedLocation(BaseModel):
    slug: str
    name: str
    latitude: float
    longitude: float
    timezone: str
    observed_temperature_c: float | None
    observed_at: datetime | None
    observed_stale: bool
    station_identifier: str | None
    modeled_temperature_c: float | None
    modeled_at: datetime | None
    today_min_c: float | None
    today_max_c: float | None
    alerts_active: int
    state: str


class OverviewResponse(BaseModel):
    generated_at: datetime
    state: Literal["ok", "degraded", "unavailable"]
    counts: dict
    providers: list[ProviderStatus]
    latest_radar_at: datetime | None
    latest_alert_sent_at: datetime | None
    coverage: Coverage | None
    coverage_label: str
    significant_alerts: list[OverviewAlert]
    saved_locations: list[OverviewSavedLocation]
    layers: list[TimestampedMapLayer]
    requests: dict
    issues: list[dict]
    storm_href: str
    safety_notice: str = SAFETY_NOTICE


class RegionQuery(BaseModel):
    bbox: str = Field(max_length=108)
    hours: int = Field(default=24, ge=1, le=168)

    @model_validator(mode="after")
    def valid_bounds(self):
        bounds(self.bbox)
        return self


class AircraftContextQuery(BaseModel):
    radius_km: float = Field(default=80, ge=5, le=250)


def _active_clause(now: datetime):
    return and_(
        alerts.c.cancelled_at.is_(None),
        alerts.c.withdrawn_at.is_(None),
        or_(alerts.c.expires_at.is_(None), alerts.c.expires_at > now),
        or_(alerts.c.ends_at.is_(None), alerts.c.ends_at > now),
        or_(alerts.c.onset_at.is_(None), alerts.c.onset_at <= now),
    )


def _point_sql(latitude: float, longitude: float):
    return func.ST_SetSRID(func.ST_MakePoint(longitude, latitude), 4326)


def _geography_point(latitude: float, longitude: float):
    return cast(_point_sql(latitude, longitude), Geography)


def _alert_rows(
    connection,
    *,
    bbox: str | None,
    now: datetime,
    hours: int | None = None,
    limit: int = 500,
):
    query = select(
        alerts,
        geometries.c.quality.label("quality"),
        geometries.c.source.label("geometry_source"),
    ).join(geometries, geometries.c.alert_id == alerts.c.id)
    query = query.where(_active_clause(now))
    if bbox:
        query = query.where(intersects_bounds(geometries.c.geometry, bbox))
    if hours is not None:
        query = query.where(alerts.c.sent_at >= now - timedelta(hours=hours))
    return list(
        connection.execute(
            query.order_by(
                alerts.c.display_priority.desc(),
                alerts.c.sent_at.desc().nulls_last(),
                alerts.c.id.desc(),
            ).limit(limit)
        ).mappings()
    )


def _dedupe_alert_rows(rows):
    found = {}
    for row in rows:
        found.setdefault(row["id"], row)
    return list(found.values())


def _alert_summaries(rows, now: datetime) -> list[AlertSummary]:
    return [
        _alert_summary(
            row,
            now,
            geometry={"quality": row["quality"]},
        )
        for row in _dedupe_alert_rows(rows)
    ]


def _nearby_alerts(
    connection,
    latitude: float,
    longitude: float,
    now: datetime,
    radius_km: float,
    limit: int = 20,
) -> tuple[list[AlertSummary], int, int, int]:
    point = _point_sql(latitude, longitude)
    distance = func.ST_Distance(
        cast(geometries.c.geometry, Geography), _geography_point(latitude, longitude)
    )
    rows = list(
        connection.execute(
            select(
                alerts,
                geometries.c.quality.label("quality"),
                distance.label("distance_m"),
                func.ST_Intersects(geometries.c.geometry, point).label("intersects"),
            )
            .join(geometries, geometries.c.alert_id == alerts.c.id)
            .where(
                _active_clause(now),
                distance <= radius_km * 1000,
            )
            .order_by(distance, alerts.c.display_priority.desc())
            .limit(limit)
        ).mappings()
    )
    intersecting = sum(1 for row in rows if row["intersects"])
    summaries = _alert_summaries(rows, now)
    active_with_geometry = connection.execute(
        select(func.count(func.distinct(alerts.c.id)))
        .select_from(alerts.join(geometries, geometries.c.alert_id == alerts.c.id))
        .where(_active_clause(now))
    ).scalar_one()
    active_total = connection.execute(
        select(func.count()).select_from(alerts).where(_active_clause(now))
    ).scalar_one()
    return (
        summaries,
        intersecting,
        len(summaries) - intersecting,
        active_total - active_with_geometry,
    )


def _airport_context(
    connection,
    row,
    now: datetime,
    settings: Settings,
    *,
    distance_km: float,
) -> AirportWeatherContext:
    weather = _latest_weather(connection, row["icao"])
    taf = _latest_taf(connection, row["icao"])
    weather_out = _weather_out(weather, now, settings) if weather is not None else None
    taf_out = _forecast_out(taf, now) if taf is not None else None
    return AirportWeatherContext(
        icao=row["icao"],
        name=row["name"],
        municipality=row["municipality"],
        latitude=float(row["latitude"]),
        longitude=float(row["longitude"]),
        elevation_m=row["elevation_m"],
        distance_km=round(distance_km, 2),
        weather=weather_out,
        forecast=taf_out,
        weather_age_seconds=(weather_out.age_seconds if weather_out else None),
        forecast_status=(taf_out.status if taf_out else None),
    )


def _nearby_airports(
    connection,
    latitude: float,
    longitude: float,
    now: datetime,
    settings: Settings,
    radius_km: float,
    limit: int = 5,
) -> list[AirportWeatherContext]:
    airports = Airport.__table__
    point = _point_sql(latitude, longitude)
    distance = func.ST_DistanceSphere(airports.c.location, point)
    rows = connection.execute(
        select(
            airports.c.icao,
            airports.c.name,
            airports.c.municipality,
            airports.c.elevation_m,
            func.ST_X(airports.c.location).label("longitude"),
            func.ST_Y(airports.c.location).label("latitude"),
            distance.label("distance_m"),
        )
        .where(
            airports.c.enabled.is_(True),
            distance <= radius_km * 1000,
        )
        .order_by(distance)
        .limit(limit)
    ).mappings()
    return [
        _airport_context(
            connection, row, now, settings, distance_km=float(row["distance_m"]) / 1000
        )
        for row in rows
    ]


def _surface_forecast(
    connection, latitude: float, longitude: float, now: datetime, settings: Settings
) -> SurfaceForecastSection:
    distance = func.ST_DistanceSphere(
        locations.c.location, _point_sql(latitude, longitude)
    )
    row = (
        connection.execute(
            select(
                locations,
                func.ST_X(locations.c.location).label("longitude"),
                func.ST_Y(locations.c.location).label("latitude"),
                distance.label("distance_m"),
            )
            .where(locations.c.enabled.is_(True), distance <= 150_000)
            .order_by(distance)
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return SurfaceForecastSection(
            location_slug=None,
            location_name=None,
            distance_km=None,
            timezone=None,
            provider=None,
            valid_at=None,
            temperature_c=None,
            apparent_temperature_c=None,
            wind_speed_kmh=None,
            wind_gust_kmh=None,
            precipitation_mm=None,
            precipitation_probability_pct=None,
            weather_code=None,
            note=SURFACE_NOTE,
        )
    series = _stored_series(
        connection,
        _latest_run(connection, row["id"], "open_meteo", "hourly"),
        now,
        "hourly",
        row["timezone"],
    )
    modeled = _modeled_current(series, now)
    value = modeled.value if modeled is not None else None
    return SurfaceForecastSection(
        location_slug=row["slug"],
        location_name=row["name"],
        distance_km=round(float(row["distance_m"]) / 1000, 2),
        timezone=row["timezone"],
        provider=modeled.provider if modeled is not None else None,
        valid_at=modeled.valid_at if modeled is not None else None,
        temperature_c=value.temperature_c if value is not None else None,
        apparent_temperature_c=(
            value.apparent_temperature_c if value is not None else None
        ),
        wind_speed_kmh=value.wind_speed_kmh if value is not None else None,
        wind_gust_kmh=value.wind_gust_kmh if value is not None else None,
        precipitation_mm=value.precipitation_mm if value is not None else None,
        precipitation_probability_pct=(
            value.precipitation_probability_pct if value is not None else None
        ),
        weather_code=value.weather_code if value is not None else None,
        note=SURFACE_NOTE,
    )


def _latest_radar(connection, limit: int = 3) -> RadarSection:
    rows = connection.execute(
        select(
            raster_frames.c.provider,
            raster_frames.c.product,
            raster_frames.c.frame_time,
            raster_products.c.title,
            raster_frames.c.attribution,
        )
        .join(
            raster_products,
            and_(
                raster_products.c.provider == raster_frames.c.provider,
                raster_products.c.product == raster_frames.c.product,
            ),
        )
        .where(raster_products.c.enabled.is_(True))
        .order_by(
            raster_frames.c.provider,
            raster_frames.c.product,
            raster_frames.c.frame_time.desc(),
        )
        .ext(distinct_on(raster_frames.c.provider, raster_frames.c.product))
        .limit(limit)
    ).mappings()
    products = [
        RadarProductContext(
            provider=row["provider"],
            product=row["product"],
            title=row["title"],
            frame_time=row["frame_time"],
            attribution=row["attribution"],
        )
        for row in rows
    ]
    latest = max((item.frame_time for item in products), default=None)
    return RadarSection(
        available=bool(products),
        latest_frame_at=latest,
        products=products,
        note=RADAR_NOTE,
    )


def _aircraft_row(connection, identifier: str):
    return (
        connection.execute(
            select(*position_columns())
            .where(positions.c.identifier == identifier)
            .order_by(positions.c.observed_at.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )


def _trail(connection, identifier: str, now: datetime, hours: int = 3) -> TrailContext:
    rows = list(
        connection.execute(
            select(*position_columns())
            .where(
                positions.c.identifier == identifier,
                positions.c.observed_at >= now - timedelta(hours=hours),
            )
            .order_by(positions.c.observed_at.desc())
            .limit(301)
        ).mappings()
    )
    truncated = len(rows) > 300
    selected = list(reversed(rows[:300]))
    return TrailContext(
        hours=hours,
        count=len(selected),
        truncated=truncated,
        points=[
            TrailPoint(
                observed_at=row["observed_at"],
                longitude=float(row["longitude"]),
                latitude=float(row["latitude"]),
                barometric_altitude_m=row["barometric_altitude_m"],
                ground_speed_mps=row["ground_speed_mps"],
                on_ground=row["on_ground"],
            )
            for row in selected
        ],
    )


def _state(values: list[bool]) -> Literal["ok", "degraded", "unavailable"]:
    if all(values):
        return "ok"
    if any(values):
        return "degraded"
    return "unavailable"


def _source_notice(provider: str):
    return {
        "provider": provider,
        "name": notice(provider).name,
        "attribution": notice(provider).attribution,
        "homepage": notice(provider).homepage,
        "license_name": notice(provider).license_name,
        "license_url": notice(provider).license_url,
    }


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return round(ordered[lower], 2)
    weight = position - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight, 2)


def _histogram(values: list[float], width: float, unit: str) -> list[CountItem]:
    if not values:
        return []
    low = math.floor(min(values) / width) * width
    high = max(values)
    bins: list[CountItem] = []
    index = 0
    while low + index * width <= high and index < 30:
        start = low + index * width
        if start > high:
            break
        end = start + width
        count = sum(1 for value in values if start <= value < end)
        if end >= high:
            count = sum(1 for value in values if start <= value <= end)
        bins.append(CountItem(label=f"{start:g}–{end:g} {unit}", count=count))
        if end >= high:
            break
        index += 1
    return bins


def _distribution(values: list[float], unit: str, width: float) -> Distribution | None:
    if not values:
        return None
    return Distribution(
        unit=unit,
        sample_count=len(values),
        minimum=round(min(values), 2),
        maximum=round(max(values), 2),
        mean=round(fmean(values), 2),
        p10=_percentile(values, 0.1),
        p50=_percentile(values, 0.5),
        p90=_percentile(values, 0.9),
        bins=_histogram(values, width, unit),
    )


def _counts(labels: list[str]) -> list[CountItem]:
    found: dict[str, int] = {}
    for label in labels:
        found[label] = found.get(label, 0) + 1
    return [
        CountItem(label=label, count=count)
        for label, count in sorted(found.items(), key=lambda item: (-item[1], item[0]))
    ]


@router.get("/aircraft/{address}/context", response_model=AircraftContextResponse)
def aircraft_weather_context(
    address: Annotated[str, Path(min_length=6, max_length=7)],
    connection: Database,
    request: Request,
    radius_km: Annotated[float, Query(ge=5, le=250)] = 80,
) -> AircraftContextResponse:
    identifier = address.lower()
    if not identifier.isalnum() or not all(
        character in "0123456789abcdef" for character in identifier
    ):
        raise HTTPException(422, "Invalid aircraft identifier")
    row = _aircraft_row(connection, identifier)
    if row is None:
        raise HTTPException(404, "Aircraft not found")
    settings = request.app.state.settings
    now = current_time(connection)
    age = max(0.0, (now - row["observed_at"]).total_seconds())
    aircraft = AircraftWeatherContext(
        identifier=row["identifier"],
        callsign=row["callsign"],
        aircraft_type=row["aircraft_type"],
        latitude=float(row["latitude"]),
        longitude=float(row["longitude"]),
        observed_at=row["observed_at"],
        collected_at=row["collected_at"],
        age_seconds=age,
        stale=age > settings.skyline_interval_seconds * 3,
        on_ground=row["on_ground"],
        barometric_altitude_m=row["barometric_altitude_m"],
        geometric_altitude_m=row["geometric_altitude_m"],
        ground_speed_mps=row["ground_speed_mps"],
        ground_track_deg=row["ground_track_deg"],
    )
    alert_items, intersecting, nearby, missing = _nearby_alerts(
        connection, aircraft.latitude, aircraft.longitude, now, radius_km
    )
    airport_items = _nearby_airports(
        connection, aircraft.latitude, aircraft.longitude, now, settings, radius_km
    )
    nearby_stations = _nearby_stations(
        connection, aircraft.latitude, aircraft.longitude, now, settings, radius_km=100
    )
    forecast = _surface_forecast(
        connection, aircraft.latitude, aircraft.longitude, now, settings
    )
    radar = _latest_radar(connection)
    sections = [bool(airport_items), bool(nearby_stations), radar.available]
    return AircraftContextResponse(
        generated_at=now,
        state=_state(sections),
        aircraft=aircraft,
        trail=_trail(connection, identifier, now),
        alerts=AircraftAlertSection(
            items=alert_items,
            radius_km=radius_km,
            intersecting_count=intersecting,
            nearby_count=nearby,
            geometry_unavailable_count=missing,
            method=(
                "Official alert alert geometry is tested for direct intersection "
                "and for geodesic distance from the latest confirmed position."
            ),
        ),
        airports=AircraftAirportSection(
            items=airport_items,
            radius_km=radius_km,
            attribution=AIRPORT_ATTRIBUTION,
        ),
        surface_observation=SurfaceStationSection(
            station=nearby_stations[0] if nearby_stations else None,
            radius_km=100,
            note=SURFACE_NOTE,
        ),
        surface_forecast=forecast,
        radar=radar,
        altitude_note=ALTITUDE_NOTE,
        caveats=[
            RADAR_NOTE,
            SURFACE_NOTE,
            ALERT_NOTE,
            "Weather context uses the latest confirmed position, not the optional "
            "estimated-motion render position.",
            "No pilot decision, turbulence, route deviation or operational hazard "
            "is inferred from map overlap.",
        ],
        attribution=(
            f"{AIRCRAFT_ATTRIBUTION}. {AIRPORT_ATTRIBUTION}. "
            f"{notice('nws').attribution}"
        ),
    )


@router.get("/airports/{icao}/context", response_model=AirportContextResponse)
def airport_weather_context(
    icao: Annotated[str, Path(pattern=r"^[A-Z][A-Z0-9]{3}$")],
    connection: Database,
    request: Request,
) -> AirportContextResponse:
    airport = Airport.__table__
    row = (
        connection.execute(
            select(
                airport.c.icao,
                airport.c.name,
                airport.c.municipality,
                airport.c.elevation_m,
                func.ST_X(airport.c.location).label("longitude"),
                func.ST_Y(airport.c.location).label("latitude"),
            )
            .where(airport.c.icao == icao, airport.c.enabled.is_(True))
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "Airport not found")
    settings = request.app.state.settings
    now = current_time(connection)
    context = _airport_context(connection, row, now, settings, distance_km=0.0)
    weather = context.weather
    taf = context.forecast
    alert_items, intersecting, nearby, missing = _nearby_alerts(
        connection, context.latitude, context.longitude, now, 40
    )
    nearby_stations = _nearby_stations(
        connection, context.latitude, context.longitude, now, settings, radius_km=60
    )
    forecast = _surface_forecast(
        connection, context.latitude, context.longitude, now, settings
    )
    radar = _latest_radar(connection)
    return AirportContextResponse(
        generated_at=now,
        state=_state(
            [
                weather is not None,
                taf is not None,
                bool(nearby_stations),
                radar.available,
            ]
        ),
        airport=context,
        official_aviation=OfficialAviationSection(
            metar=weather,
            taf=taf,
            attribution=AIRPORT_ATTRIBUTION,
            note=(
                "METAR and TAF are official aviation weather from the NOAA "
                "Aviation Weather Center. The general forecast below is separate."
            ),
        ),
        alerts=AircraftAlertSection(
            items=alert_items,
            radius_km=40,
            intersecting_count=intersecting,
            nearby_count=nearby,
            geometry_unavailable_count=missing,
            method=(
                "Active official alert areas intersecting the airport or within "
                "40 km are listed with geometry quality."
            ),
        ),
        station=SurfaceStationSection(
            station=nearby_stations[0] if nearby_stations else None,
            radius_km=60,
            note=SURFACE_NOTE,
        ),
        forecast=forecast,
        radar=radar,
        storm_href=f"/storm?airport={icao}",
        skyline_href=f"/skyline/airports/{icao}",
        caveats=[
            AIRPORT_FORECAST_NOTE,
            RADAR_NOTE,
            ALERT_NOTE,
            "Radar imagery is contextual and is not an airport observation or a "
            "flight-planning product.",
        ],
    )


@router.get("/analytics/region", response_model=RegionAnalyticsResponse)
def region_analytics(
    connection: Database,
    request: Request,
    query: Annotated[RegionQuery, Query()],
) -> RegionAnalyticsResponse:
    now = current_time(connection)
    start = now - timedelta(hours=query.hours)
    west, south, east, north = bounds(query.bbox)
    region = Coverage(west=west, south=south, east=east, north=north)

    station_rows = list(
        connection.execute(
            select(
                stations,
                func.ST_X(stations.c.location).label("longitude"),
                func.ST_Y(stations.c.location).label("latitude"),
            )
            .where(intersects_bounds(stations.c.location, query.bbox))
            .order_by(stations.c.station_identifier)
        ).mappings()
    )
    region_station_ids = [row["id"] for row in station_rows]
    observation_rows = []
    if region_station_ids:
        observation_rows = list(
            connection.execute(
                select(
                    observations.c.station_id,
                    observations.c.observed_at,
                    observations.c.temperature_c,
                    observations.c.wind_speed_kmh,
                    observations.c.sea_level_pressure_hpa,
                    observations.c.barometric_pressure_hpa,
                )
                .where(
                    observations.c.station_id.in_(region_station_ids),
                    observations.c.observed_at >= start,
                    observations.c.observed_at <= now,
                )
                .order_by(observations.c.observed_at)
                .limit(20000)
            ).mappings()
        )
    latest: dict[int, dict] = {}
    for row in observation_rows:
        latest[row["station_id"]] = row
    temperatures = [
        float(row["temperature_c"])
        for row in latest.values()
        if row["temperature_c"] is not None
    ]
    wind_speeds = [
        float(row["wind_speed_kmh"])
        for row in latest.values()
        if row["wind_speed_kmh"] is not None
    ]
    pressures: dict[datetime, list[float]] = {}
    for row in observation_rows:
        pressure = (
            row["sea_level_pressure_hpa"]
            if row["sea_level_pressure_hpa"] is not None
            else row["barometric_pressure_hpa"]
        )
        if pressure is None:
            continue
        hour = row["observed_at"].replace(minute=0, second=0, microsecond=0)
        pressures.setdefault(hour, []).append(float(pressure))
    pressure_trend = [
        PressurePoint(
            hour=hour,
            mean_hpa=round(fmean(values), 2),
            sample_count=len(values),
        )
        for hour, values in sorted(pressures.items())
    ]
    latest_observation_at = max(
        (row["observed_at"] for row in latest.values()), default=None
    )

    alert_rows = _alert_rows(connection, bbox=query.bbox, now=now, limit=1000)
    alert_items = _alert_summaries(alert_rows, now)
    recent_rows = connection.execute(
        select(
            alerts,
            geometries.c.quality.label("quality"),
            geometries.c.source.label("geometry_source"),
        )
        .join(geometries, geometries.c.alert_id == alerts.c.id)
        .where(
            alerts.c.sent_at >= start,
            intersects_bounds(geometries.c.geometry, query.bbox),
        )
        .order_by(alerts.c.sent_at.desc().nulls_last(), alerts.c.id.desc())
        .limit(200)
    ).mappings()
    recent = []
    seen = set()
    for row in recent_rows:
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        recent.append(
            RecentAlert(
                id=row["id"],
                event=row["event"],
                headline=row["headline"],
                severity=row["severity"],
                kind=alert_kind(row["event"]),
                sent_at=row["sent_at"],
                expires_at=row["expires_at"] or row["ends_at"],
                state=_alert_state(row, now),
                geometry_quality=row["quality"],
                source_url=row["source_url"],
            )
        )
        if len(recent) >= 20:
            break
    active_total = connection.execute(
        select(func.count()).select_from(alerts).where(_active_clause(now))
    ).scalar_one()
    active_with_geometry = connection.execute(
        select(func.count(func.distinct(alerts.c.id)))
        .select_from(alerts.join(geometries, geometries.c.alert_id == alerts.c.id))
        .where(_active_clause(now))
    ).scalar_one()

    comparisons = location_comparisons(connection, request)
    in_region = [
        item
        for item in comparisons.items
        if west <= item.longitude <= east and south <= item.latitude <= north
    ]
    forecasts = [
        ForecastSummary(
            slug=item.slug,
            name=item.name,
            latitude=item.latitude,
            longitude=item.longitude,
            timezone=item.timezone,
            station_identifier=item.station_identifier,
            station_distance_km=item.station_distance_km,
            observed_temperature_c=item.observed_temperature_c,
            observed_at=item.observed_at,
            modeled_temperature_c=item.modeled_temperature_c,
            modeled_at=item.modeled_at,
            modeled_provider=item.modeled_provider,
            today_min_c=item.today_min_c,
            today_max_c=item.today_max_c,
            today_precipitation_probability_pct=item.today_precipitation_probability_pct,
            alerts_active=item.alerts_active,
            state=item.state,
        )
        for item in in_region
    ]

    counts_by_event = _counts([item.event for item in alert_items])
    counts_by_severity = _counts(
        [item.severity or "Unspecified" for item in alert_items]
    )
    data_available = bool(observation_rows or alert_items or in_region or recent)
    return RegionAnalyticsResponse(
        generated_at=now,
        state=(
            "ok"
            if data_available and not comparisons.issues
            else "degraded"
            if data_available
            else "unavailable"
        ),
        region=region,
        window={
            "start": start,
            "end": now,
            "hours": query.hours,
            "label": "Rolling window ending at the server clock",
        },
        method="station_based",
        alerts={
            "active_count": len(alert_items),
            "intersecting_region": len(alert_items),
            "by_event": [item.model_dump() for item in counts_by_event],
            "by_severity": [item.model_dump() for item in counts_by_severity],
            "method": (
                "Active official alerts whose stored alert geometry intersects "
                "the region bounding box. Alerts without usable geometry are "
                "excluded from the spatial count."
            ),
        },
        stations=StationAnalytics(
            stations_in_region=len(station_rows),
            reporting_stations=len(latest),
            latest_observation_at=latest_observation_at,
            temperature=_distribution(temperatures, "°C", 2),
            wind_speed=_distribution(wind_speeds, "km/h", 5),
            pressure_trend=pressure_trend,
            method="station_based",
            note=(
                "One latest observation per in-region station in the window. "
                "Values are not area-weighted and stations are not evenly spaced. "
                "Pressure uses MSL pressure when present, otherwise barometric "
                "pressure, averaged by UTC hour."
            ),
        ),
        forecasts=forecasts,
        saved_locations=in_region,
        recent_alerts=recent,
        alerts_without_geometry_in_scope=int(active_total - active_with_geometry),
        sources=[
            _source_notice("nws"),
            _source_notice("open_meteo"),
        ],
        issues=[item.model_dump() for item in comparisons.issues],
        caveats=[
            "Regional statistics are station-based, not area-weighted.",
            "No regional precipitation coverage is calculated because the stored "
            "radar catalog does not provide a validated reflectivity-to-rate "
            "mapping over the region.",
            "Official alert counts depend on stored geometry and the configured "
            "collection scope.",
            "Forecast summaries come from saved locations only; they are general "
            "surface forecasts, not official aviation weather.",
        ],
    )


@router.get("/overview", response_model=OverviewResponse)
def storm_overview(connection: Database, request: Request) -> OverviewResponse:
    now = current_time(connection)
    status = storm_status(connection, request)
    alert_rows = _alert_rows(connection, bbox=None, now=now, limit=500)
    alert_items = _alert_summaries(alert_rows, now)
    warnings = [item for item in alert_items if item.kind == "warning"]
    significant = sorted(
        alert_items,
        key=lambda item: (
            -(item.display_priority or 0),
            -(item.sent_at.timestamp() if item.sent_at else 0),
        ),
    )[:5]
    comparisons = location_comparisons(connection, request)
    saved = [
        OverviewSavedLocation(
            slug=item.slug,
            name=item.name,
            latitude=item.latitude,
            longitude=item.longitude,
            timezone=item.timezone,
            observed_temperature_c=item.observed_temperature_c,
            observed_at=item.observed_at,
            observed_stale=item.observed_stale,
            station_identifier=item.station_identifier,
            modeled_temperature_c=item.modeled_temperature_c,
            modeled_at=item.modeled_at,
            today_min_c=item.today_min_c,
            today_max_c=item.today_max_c,
            alerts_active=item.alerts_active,
            state=item.state,
        )
        for item in comparisons.items[:6]
    ]
    radar = _latest_radar(connection, limit=10)
    coverage_rows = (
        connection.execute(
            select(
                func.min(raster_products.c.coverage_min_lon).label("west"),
                func.min(raster_products.c.coverage_min_lat).label("south"),
                func.max(raster_products.c.coverage_max_lon).label("east"),
                func.max(raster_products.c.coverage_max_lat).label("north"),
            ).where(
                raster_products.c.enabled.is_(True),
                raster_products.c.coverage_min_lon.is_not(None),
            )
        )
        .mappings()
        .one()
    )
    coverage = (
        Coverage(
            west=float(coverage_rows["west"]),
            south=float(coverage_rows["south"]),
            east=float(coverage_rows["east"]),
            north=float(coverage_rows["north"]),
        )
        if coverage_rows["west"] is not None
        else None
    )
    latest_alert_sent = max(
        (item.sent_at for item in alert_items if item.sent_at is not None), default=None
    )
    layers: list[TimestampedMapLayer] = []
    if radar.products:
        newest = max(radar.products, key=lambda item: item.frame_time)
        layers.append(
            TimestampedMapLayer(
                id="overview-radar",
                module="storm",
                label=newest.title,
                kind="raster",
                provider=newest.provider,
                product=newest.product,
                classification="observation",
                observed_at=newest.frame_time,
                generated_at=now,
                coverage=coverage,
                display_resolution="Provider raster tiles",
                attribution=newest.attribution,
                limitations=[RADAR_NOTE],
            )
        )
    if alert_items:
        layers.append(
            TimestampedMapLayer(
                id="overview-alerts",
                module="storm",
                label="Official weather alerts",
                kind="alert",
                provider="nws",
                product="alerts",
                classification="official_alert",
                issued_at=latest_alert_sent,
                generated_at=now,
                coverage=None,
                attribution=notice("nws").attribution,
                limitations=[ALERT_NOTE],
            )
        )
    if saved:
        layers.append(
            TimestampedMapLayer(
                id="overview-locations",
                module="storm",
                label="Saved location weather",
                kind="station",
                provider="open_meteo",
                product="hourly",
                classification="forecast",
                observed_at=max(
                    (
                        item.observed_at
                        for item in saved
                        if item.observed_at is not None
                    ),
                    default=None,
                ),
                valid_at=max(
                    (item.modeled_at for item in saved if item.modeled_at is not None),
                    default=None,
                ),
                generated_at=now,
                units="°C · km/h · mm",
                attribution=notice("open_meteo").attribution,
                limitations=["Saved-location values are forecasts, not observations."],
            )
        )
    return OverviewResponse(
        generated_at=now,
        state=status.state,
        counts={
            "alerts_active": len(alert_items),
            "warnings_active": len(warnings),
            "saved_locations": len(saved),
            "radar_products": len(radar.products),
            "stations": status.counts.stations,
            "alerts_total": status.counts.alerts_total,
        },
        providers=status.providers,
        latest_radar_at=radar.latest_frame_at,
        latest_alert_sent_at=latest_alert_sent,
        coverage=coverage,
        coverage_label=(
            "Combined stored radar coverage across all enabled products"
            if coverage is not None
            else "Coverage metadata unavailable"
        ),
        significant_alerts=[
            OverviewAlert(
                id=item.id,
                event=item.event,
                headline=item.headline,
                severity=item.severity,
                kind=item.kind,
                sent_at=item.sent_at,
                expires_at=item.expires_at or item.ends_at,
                geometry_quality=item.geometry_quality,
                source_url=item.source_url,
            )
            for item in significant
        ],
        saved_locations=saved,
        layers=layers,
        requests={},
        issues=[item.model_dump() for item in status.issues],
        storm_href="/storm",
    )


# Re-export source health for future modules without creating another endpoint.
__all__ = [
    "aircraft_weather_context",
    "airport_weather_context",
    "region_analytics",
    "router",
    "storm_overview",
]
