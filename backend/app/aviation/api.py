"""Same-origin airport intelligence, aviation weather and traffic API."""

import math
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from geoalchemy2 import Geography
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, cast, func, select
from sqlalchemy.dialects.postgresql import distinct_on

from app.api_queries import Database, GeoJSONResponse
from app.aviation.collector import PROVIDER as WEATHER_PROVIDER
from app.aviation.models import (
    Airport,
    AirportDataset,
    AirportRunway,
    AviationTaf,
    AviationWeatherObservation,
    AviationWeatherState,
)
from app.aviation.runway_inference import (
    AirportContext,
    Fix,
    RunwayContext,
    RunwayEndContext,
    assess_runways,
)
from app.aviation.traffic import (
    airport_by_icao,
    airport_history_coverage,
    collection_coverage,
    nearby_aircraft_counts,
    traffic_aircraft,
    traffic_history,
    traffic_summary,
)
from app.aviation.weather import (
    HPA_TO_INHG,
    KNOTS_TO_MPS,
    METERS_PER_STATUTE_MILE,
    flight_category_limitation,
    forecast_status,
    metar_freshness,
    wind_components,
)
from app.collectors.skyline import current_time, positions, requests
from app.config import Settings

router = APIRouter(prefix="/api/skyline", tags=["SKYLINE airport intelligence"])
ICAO_PATTERN = r"^[A-Z][A-Z0-9]{3}$"
RADIUS_OPTIONS = (5, 10, 25, 50)
INFERENCE_FIX_LIMIT = 2000
airports_table = Airport.__table__
runways_table = AirportRunway.__table__
datasets_table = AirportDataset.__table__
observations_table = AviationWeatherObservation.__table__
tafs_table = AviationTaf.__table__
state_table = AviationWeatherState.__table__
AIRCRAFT_ATTRIBUTION = "Aircraft data from adsb.lol, available under ODbL 1.0"
WEATHER_ATTRIBUTION = "Aviation weather from the NOAA Aviation Weather Center data API"
REFERENCE_ATTRIBUTION = (
    "Airport and runway reference data from OurAirports (public domain)"
)


class CloudLayerOut(BaseModel):
    cover: str
    base_ft_agl: int | None
    base_m_agl: float | None
    type: str | None


class AirportWeatherOut(BaseModel):
    icao: str
    provider: str
    report_type: str
    observation_time: datetime
    report_time: datetime | None
    collected_at: datetime
    raw_text: str
    is_correction: bool
    wind_direction_deg: int | None
    wind_speed_kt: float | None
    wind_speed_mps: float | None
    wind_gust_kt: float | None
    wind_gust_mps: float | None
    wind_variable_from_deg: int | None
    wind_variable_to_deg: int | None
    visibility_sm: float | None
    visibility_m: float | None
    visibility_qualifier: str | None
    temperature_c: float | None
    temperature_f: float | None
    dewpoint_c: float | None
    dewpoint_f: float | None
    altimeter_hpa: float | None
    altimeter_inhg: float | None
    sea_level_pressure_hpa: float | None
    cloud_layers: list[CloudLayerOut]
    ceiling_ft_agl: int | None
    ceiling_m_agl: float | None
    ceiling_basis: Literal[
        "cloud_layer", "vertical_visibility", "none_reported", "unavailable"
    ]
    vertical_visibility_ft: int | None
    weather_phenomena: str | None
    flight_category: Literal["VFR", "MVFR", "IFR", "LIFR"] | None
    flight_category_source: Literal["provider", "derived", "insufficient"] | None
    flight_category_limitation: str | None
    age_seconds: int
    freshness: Literal["recent", "aging", "stale"]
    source_metadata: dict


class ProviderStatusOut(BaseModel):
    product: Literal["metar", "taf"]
    provider: str
    enabled: bool
    state: Literal["paused", "waiting", "fresh", "degraded", "stale", "cooldown"]
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_valid_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    last_station_count: int | None
    missing_stations: list[str]
    cooldown_until: datetime | None
    interval_seconds: int
    retention_days: int


class ForecastPeriodOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    kind: Literal["prevailing", "tempo", "becmg", "prob"]
    change: str | None
    probability: int | None
    start: datetime = Field(alias="from")
    end: datetime = Field(alias="to")
    status: Literal["upcoming", "active", "ended"]
    wind_direction_deg: int | None
    wind_speed_kt: float | None
    wind_gust_kt: float | None
    visibility_sm: float | None
    visibility_qualifier: str | None
    clouds: list[CloudLayerOut]
    ceiling_ft_agl: int | None
    vertical_visibility_ft: int | None
    weather: str | None
    flight_category: Literal["VFR", "MVFR", "IFR", "LIFR"] | None
    flight_category_source: Literal["derived", "insufficient"] | None


class ForecastOut(BaseModel):
    icao: str
    provider: str
    issued_at: datetime
    valid_from: datetime
    valid_to: datetime
    collected_at: datetime
    raw_text: str
    is_amendment: bool
    is_correction: bool
    is_cancelled: bool
    status: Literal["upcoming", "valid", "expired"]
    periods: list[ForecastPeriodOut]
    source_metadata: dict
    age_seconds: int


class ForecastReferenceOut(BaseModel):
    issued_at: datetime
    valid_to: datetime
    status: Literal["upcoming", "valid", "expired"]


class RunwayEndOut(BaseModel):
    ident: str | None
    latitude: float | None
    longitude: float | None
    elevation_m: float | None
    heading_true_deg: float | None
    displaced_threshold_m: float | None


class RunwayWindOut(BaseModel):
    runway_id: int
    designation: str
    runway_end: str
    heading_true_deg: float
    headwind_kt: float | None
    tailwind_kt: float | None
    crosswind_kt: float | None
    crosswind_side: Literal["left", "right"] | None
    gust_headwind_kt: float | None
    gust_crosswind_kt: float | None
    available: bool
    calm: bool
    variable: bool
    reason: str | None


class RunwayOut(BaseModel):
    id: int
    designation: str
    length_m: float | None
    width_m: float | None
    surface: str | None
    lighted: bool
    closed: bool
    geometry_available: bool
    le: RunwayEndOut
    he: RunwayEndOut
    wind: list[RunwayWindOut]


class RunwaysOut(BaseModel):
    icao: str
    observation_time: datetime | None
    observation_age_seconds: int | None
    wind_reference: Literal["true"] = "true"
    wind_direction_deg: int | None
    wind_speed_kt: float | None
    wind_gust_kt: float | None
    calm: bool
    variable: bool
    runways: list[RunwayOut]
    notes: list[str]


class AirportConditionOut(BaseModel):
    icao: str
    iata: str | None
    name: str
    municipality: str | None
    country: str
    latitude: float
    longitude: float
    elevation_m: float | None
    timezone: str | None
    airport_type: str
    weather: AirportWeatherOut | None
    freshness: Literal["recent", "aging", "stale", "unknown"]
    age_seconds: int | None
    nearby_aircraft: int | None
    nearby_radius_nm: int
    forecast: ForecastReferenceOut | None
    weather_provider: ProviderStatusOut


class AirportListOut(BaseModel):
    items: list[AirportConditionOut]
    radius_nm: int
    generated_at: datetime
    recent_minutes: int
    stale_minutes: int
    attribution: str = WEATHER_ATTRIBUTION
    reference_attribution: str = REFERENCE_ATTRIBUTION


class AirportDetailOut(AirportConditionOut):
    iso_region: str | None
    scheduled_service: bool
    home_link: str | None
    wikipedia_link: str | None
    source: str
    source_url: str
    dataset_version: str
    retrieved_at: datetime
    runway_count: int
    runways_with_geometry: int
    traffic: dict
    updated_at: datetime


class AirportFeatureProperties(BaseModel):
    icao: str
    iata: str | None
    name: str
    flight_category: Literal["VFR", "MVFR", "IFR", "LIFR"] | None
    freshness: Literal["recent", "aging", "stale", "unknown"]
    nearby_aircraft: int | None
    longitude: float
    latitude: float


class AirportPoint(BaseModel):
    type: Literal["Point"] = "Point"
    coordinates: tuple[float, float]


class AirportFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    id: str
    geometry: AirportPoint
    properties: AirportFeatureProperties


class AirportMapOut(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[AirportFeature]
    total: int
    radius_nm: int
    generated_at: datetime


class WeatherHistoryPoint(BaseModel):
    observation_time: datetime
    report_type: str
    temperature_c: float | None
    dewpoint_c: float | None
    wind_direction_deg: int | None
    wind_speed_kt: float | None
    wind_gust_kt: float | None
    visibility_sm: float | None
    ceiling_ft_agl: int | None
    altimeter_hpa: float | None
    flight_category: Literal["VFR", "MVFR", "IFR", "LIFR"] | None
    flight_category_source: str | None


class WeatherHistoryOut(BaseModel):
    icao: str
    hours: int
    observation_count: int
    points: list[WeatherHistoryPoint]
    truncated: bool
    attribution: str = WEATHER_ATTRIBUTION


class NearbyAircraftOut(BaseModel):
    identifier: str
    callsign: str | None
    aircraft_type: str | None
    latitude: float
    longitude: float
    distance_nm: float
    bearing_deg: float
    barometric_altitude_m: float | None
    geometric_altitude_m: float | None
    ground_speed_mps: float | None
    ground_track_deg: float | None
    vertical_rate_mps: float | None
    on_ground: bool | None
    observed_at: datetime
    collected_at: datetime
    age_seconds: int
    stale: bool
    region: str | None


class TrafficSummaryOut(BaseModel):
    total: int
    airborne: int
    on_ground: int
    ground_status_unknown: int
    fresh: int
    stale: int
    radius_nm: int
    observation_count: int
    first_observed_at: datetime | None
    last_observed_at: datetime | None


class CoverageOut(BaseModel):
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    latest_observation_at: datetime | None
    monitored_regions: int
    poll_interval_seconds: int
    observation_count: int
    distinct_aircraft: int
    first_observed_at: datetime | None
    last_observed_at: datetime | None


class AirportTrafficOut(BaseModel):
    icao: str
    radius_nm: int
    generated_at: datetime
    summary: TrafficSummaryOut
    aircraft: list[NearbyAircraftOut]
    truncated: bool
    limit: int
    offset: int
    coverage: CoverageOut
    attribution: str = AIRCRAFT_ATTRIBUTION


class TrafficBucketOut(BaseModel):
    bucket: datetime
    unique_aircraft: int
    observations: int
    airborne_observations: int
    airborne_aircraft: int
    ground_aircraft: int
    ground_unknown_aircraft: int


class TrafficHistoryOut(BaseModel):
    icao: str
    radius_nm: int
    hours: int
    bucket_seconds: int
    points: list[TrafficBucketOut]
    truncated: bool
    expected_buckets: int
    empty_buckets: int
    methodology: str
    attribution: str = AIRCRAFT_ATTRIBUTION


class InferenceCandidateOut(BaseModel):
    runway_id: int
    designation: str
    runway_end: str
    heading_true_deg: float | None
    supporting_observations: int
    distinct_aircraft: int
    points: int
    first_observation_at: datetime
    last_observation_at: datetime
    temporal_coverage_seconds: int
    max_gap_seconds: int
    median_alignment_deg: float
    median_cross_track_m: float
    altitude_references: list[str]
    evidence_quality: Literal["insufficient", "low", "moderate", "strong"]
    explanation: str


class InferenceWindowOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    hours: int
    start: datetime = Field(alias="from")
    end: datetime = Field(alias="to")


class AmbiguityOut(BaseModel):
    ambiguous: bool
    note: str | None
    candidate_runways: list[str]


class CadenceOut(BaseModel):
    median_gap_seconds: int | None
    gap_count: int
    supported: bool
    reason: str | None


class DirectionalInferenceOut(BaseModel):
    supported: bool
    reason: str | None


class RunwayInferenceOut(BaseModel):
    icao: str
    methodology_version: str
    generated_at: datetime
    window: InferenceWindowOut
    radius_nm: int
    evidence_quality: Literal["insufficient", "low", "moderate", "strong"]
    insufficient_reason: str | None
    directional_inference: DirectionalInferenceOut
    observation_cadence: CadenceOut
    candidates: list[InferenceCandidateOut]
    ambiguity: AmbiguityOut
    conflicts: dict
    closed_runways: list[str]
    excluded_ground_observations: int
    explanation: str
    observations_considered: int
    truncated: bool


class ReferenceDatasetOut(BaseModel):
    source: str
    source_url: str
    dictionary_url: str | None
    license: str
    version: str
    retrieved_at: datetime
    airport_count: int
    runway_count: int
    updated_at: datetime


class AviationSourcesOut(BaseModel):
    reference: ReferenceDatasetOut | None
    metar: ProviderStatusOut
    taf: ProviderStatusOut
    aircraft: dict
    recent_minutes: int
    stale_minutes: int
    notes: list[str]


def _airport(connection: Connection, icao: str):
    row = airport_by_icao(connection, icao)
    if row is None or not row.enabled:
        raise HTTPException(404, "Airport not found")
    return row


def _latest_weather(connection: Connection, icao: str):
    return (
        connection.execute(
            select(observations_table)
            .where(observations_table.c.icao == icao)
            .order_by(
                observations_table.c.observation_time.desc(),
                observations_table.c.report_time.desc().nulls_last(),
                observations_table.c.is_correction.desc(),
            )
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )


def _latest_taf(connection: Connection, icao: str):
    return (
        connection.execute(
            select(tafs_table)
            .where(tafs_table.c.icao == icao)
            .order_by(tafs_table.c.issued_at.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )


def _provider_states(connection: Connection) -> dict:
    return {
        row.product: row for row in connection.execute(select(state_table)).mappings()
    }


def _provider_status(
    settings: Settings, product: str, row, now: datetime
) -> ProviderStatusOut:
    enabled = settings.aviation_weather_enabled
    interval = (
        settings.aviation_metar_interval_seconds
        if product == "metar"
        else settings.aviation_taf_interval_seconds
    )
    retention = (
        settings.aviation_metar_retention_days
        if product == "metar"
        else settings.aviation_taf_retention_days
    )
    if not enabled:
        state = "paused"
    elif row is None or row.last_success_at is None:
        state = "waiting"
    elif row.cooldown_until is not None and row.cooldown_until > now:
        state = "cooldown"
    elif row.last_success_at < now - timedelta(seconds=3 * interval):
        state = "stale"
    elif row.last_error or (row.last_missing_stations or []):
        state = "degraded"
    else:
        state = "fresh"
    return ProviderStatusOut(
        product=product,
        provider=WEATHER_PROVIDER,
        enabled=enabled,
        state=state,
        last_attempt_at=row.last_attempt_at if row else None,
        last_success_at=row.last_success_at if row else None,
        last_valid_at=row.last_valid_at if row else None,
        last_error=row.last_error if row else None,
        consecutive_failures=row.consecutive_failures if row else 0,
        last_station_count=row.last_station_count if row else None,
        missing_stations=list(row.last_missing_stations or []) if row else [],
        cooldown_until=row.cooldown_until if row else None,
        interval_seconds=interval,
        retention_days=retention,
    )


def _bearing_deg(
    latitude: float, longitude: float, point_latitude: float, point_longitude: float
) -> float:
    """Initial true bearing from the airport to a nearby observation."""
    lat1 = math.radians(latitude)
    lat2 = math.radians(point_latitude)
    delta = math.radians(point_longitude - longitude)
    y = math.sin(delta) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(
        delta
    )
    return round((math.degrees(math.atan2(y, x)) + 360) % 360, 1)


def _cloud_layers(layers: list[dict]) -> list[CloudLayerOut]:
    return [
        CloudLayerOut(
            cover=layer["cover"],
            base_ft_agl=layer.get("base_ft_agl"),
            base_m_agl=(
                None
                if layer.get("base_ft_agl") is None
                else round(layer["base_ft_agl"] * 0.3048, 1)
            ),
            type=layer.get("type"),
        )
        for layer in layers
    ]


def _weather_out(row, now: datetime, settings: Settings) -> AirportWeatherOut:
    freshness, age = metar_freshness(
        row.observation_time,
        now,
        settings.aviation_metar_recent_minutes,
        settings.aviation_metar_stale_minutes,
    )
    clouds_available = bool(
        row.source_metadata.get("clouds_available", True if row.cloud_layers else False)
    )
    if row.vertical_visibility_ft is not None and (
        row.ceiling_ft_agl is None or row.vertical_visibility_ft <= row.ceiling_ft_agl
    ):
        basis = "vertical_visibility"
    elif row.ceiling_ft_agl is not None:
        basis = "cloud_layer"
    elif row.cloud_layers or clouds_available:
        basis = "none_reported"
    else:
        basis = "unavailable"
    limitation = flight_category_limitation(
        row.flight_category_source,
        row.visibility_sm,
        row.ceiling_ft_agl,
        clouds_available,
    )
    return AirportWeatherOut(
        icao=row.icao,
        provider=row.provider,
        report_type=row.report_type,
        observation_time=row.observation_time,
        report_time=row.report_time,
        collected_at=row.collected_at,
        raw_text=row.raw_text,
        is_correction=row.is_correction,
        wind_direction_deg=row.wind_direction_deg,
        wind_speed_kt=row.wind_speed_kt,
        wind_speed_mps=(
            None
            if row.wind_speed_kt is None
            else round(row.wind_speed_kt * KNOTS_TO_MPS, 2)
        ),
        wind_gust_kt=row.wind_gust_kt,
        wind_gust_mps=(
            None
            if row.wind_gust_kt is None
            else round(row.wind_gust_kt * KNOTS_TO_MPS, 2)
        ),
        wind_variable_from_deg=row.wind_variable_from_deg,
        wind_variable_to_deg=row.wind_variable_to_deg,
        visibility_sm=row.visibility_sm,
        visibility_m=(
            None
            if row.visibility_sm is None
            else round(row.visibility_sm * METERS_PER_STATUTE_MILE)
        ),
        visibility_qualifier=row.visibility_qualifier,
        temperature_c=row.temperature_c,
        temperature_f=(
            None
            if row.temperature_c is None
            else round(row.temperature_c * 9 / 5 + 32, 1)
        ),
        dewpoint_c=row.dewpoint_c,
        dewpoint_f=(
            None if row.dewpoint_c is None else round(row.dewpoint_c * 9 / 5 + 32, 1)
        ),
        altimeter_hpa=row.altimeter_hpa,
        altimeter_inhg=(
            None
            if row.altimeter_hpa is None
            else round(row.altimeter_hpa * HPA_TO_INHG, 2)
        ),
        sea_level_pressure_hpa=row.sea_level_pressure_hpa,
        cloud_layers=_cloud_layers(row.cloud_layers),
        ceiling_ft_agl=row.ceiling_ft_agl,
        ceiling_m_agl=(
            None
            if row.ceiling_ft_agl is None
            else round(row.ceiling_ft_agl * 0.3048, 1)
        ),
        ceiling_basis=basis,
        vertical_visibility_ft=row.vertical_visibility_ft,
        weather_phenomena=row.weather_phenomena,
        flight_category=row.flight_category,
        flight_category_source=row.flight_category_source,
        flight_category_limitation=limitation,
        age_seconds=age,
        freshness=freshness,
        source_metadata=row.source_metadata,
    )


def _forecast_out(row, now: datetime) -> ForecastOut:
    periods = []
    for period in row.periods:
        start = datetime.fromisoformat(period["from"])
        end = datetime.fromisoformat(period["to"])
        period_status = (
            "upcoming" if now < start else "ended" if now > end else "active"
        )
        periods.append(
            ForecastPeriodOut.model_validate(
                {
                    **period,
                    "clouds": _cloud_layers(period.get("clouds") or []),
                    "status": period_status,
                }
            )
        )
    return ForecastOut(
        icao=row.icao,
        provider=row.provider,
        issued_at=row.issued_at,
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        collected_at=row.collected_at,
        raw_text=row.raw_text,
        is_amendment=row.is_amendment,
        is_correction=row.is_correction,
        is_cancelled=row.is_cancelled,
        status=forecast_status(row.valid_from, row.valid_to, now),
        periods=periods,
        source_metadata=row.source_metadata,
        age_seconds=max(0, int((now - row.issued_at).total_seconds())),
    )


def _condition(
    row,
    weather,
    taf,
    provider: dict,
    count: int | None,
    radius_nm: int,
    now: datetime,
    settings: Settings,
) -> AirportConditionOut:
    payload = _weather_out(weather, now, settings) if weather is not None else None
    reference = None
    if taf is not None:
        reference = ForecastReferenceOut(
            issued_at=taf.issued_at,
            valid_to=taf.valid_to,
            status=forecast_status(taf.valid_from, taf.valid_to, now),
        )
    return AirportConditionOut(
        icao=row.icao,
        iata=row.iata,
        name=row["name"],
        municipality=row.municipality,
        country=row.country,
        latitude=row.latitude,
        longitude=row.longitude,
        elevation_m=row.elevation_m,
        timezone=row.timezone,
        airport_type=row.airport_type,
        weather=payload,
        freshness=payload.freshness if payload else "unknown",
        age_seconds=payload.age_seconds if payload else None,
        nearby_aircraft=count,
        nearby_radius_nm=radius_nm,
        forecast=reference,
        weather_provider=provider,
    )


def _latest_map(connection: Connection, table, order, icaos: list[str]) -> dict:
    if not icaos:
        return {}
    rows = connection.execute(
        select(table)
        .where(table.c.icao.in_(icaos))
        .ext(distinct_on(table.c.icao))
        .order_by(table.c.icao, order.desc())
    ).mappings()
    return {row.icao: row for row in rows}


def _airport_rows(connection: Connection, icaos: list[str] | None = None):
    query = select(
        *[column for column in airports_table.c if column.name != "location"],
        func.ST_X(airports_table.c.location).label("longitude"),
        func.ST_Y(airports_table.c.location).label("latitude"),
    ).where(airports_table.c.enabled.is_(True))
    if icaos:
        query = query.where(airports_table.c.icao.in_(icaos))
    return list(connection.execute(query.order_by(airports_table.c.icao)).mappings())


def _provider_pair(connection: Connection, settings: Settings, now: datetime):
    states = _provider_states(connection)
    return {
        product: _provider_status(settings, product, states.get(product), now)
        for product in ("metar", "taf")
    }


@router.get("/airports")
def list_airports(
    connection: Database,
    request: Request,
    radius_nm: Annotated[int, Query()] = 10,
    icao: Annotated[str | None, Query(max_length=200)] = None,
) -> AirportListOut:
    if radius_nm not in RADIUS_OPTIONS:
        raise HTTPException(422, "radius_nm must be one of 5, 10, 25 or 50")
    codes = None
    if icao:
        codes = sorted(
            {part.strip().upper() for part in icao.split(",") if part.strip()}
        )
        if not codes or any(len(code) != 4 or not code.isalnum() for code in codes):
            raise HTTPException(422, "Invalid airport identifier")
    rows = _airport_rows(connection, codes)
    settings = request.app.state.settings
    now = current_time(connection)
    codes = [row.icao for row in rows]
    weather = _latest_map(
        connection, observations_table, observations_table.c.observation_time, codes
    )
    forecasts = _latest_map(connection, tafs_table, tafs_table.c.issued_at, codes)
    states = _provider_states(connection)
    provider = {
        product: _provider_status(settings, product, states.get(product), now)
        for product in ("metar", "taf")
    }
    counts = nearby_aircraft_counts(
        connection,
        [(row.icao, row.longitude, row.latitude) for row in rows],
        radius_nm * 1852,
    )
    return AirportListOut(
        items=[
            _condition(
                row,
                weather.get(row.icao),
                forecasts.get(row.icao),
                provider["metar"],
                counts.get(row.icao, 0),
                radius_nm,
                now,
                settings,
            )
            for row in rows
        ],
        radius_nm=radius_nm,
        generated_at=now,
        recent_minutes=settings.aviation_metar_recent_minutes,
        stale_minutes=settings.aviation_metar_stale_minutes,
    )


@router.get("/airports/geojson", response_class=GeoJSONResponse)
def airport_map(
    connection: Database, request: Request, radius_nm: Annotated[int, Query()] = 10
) -> AirportMapOut:
    if radius_nm not in RADIUS_OPTIONS:
        raise HTTPException(422, "radius_nm must be one of 5, 10, 25 or 50")
    settings = request.app.state.settings
    now = current_time(connection)
    rows = _airport_rows(connection)
    codes = [row.icao for row in rows]
    weather = _latest_map(
        connection, observations_table, observations_table.c.observation_time, codes
    )
    counts = nearby_aircraft_counts(
        connection,
        [(row.icao, row.longitude, row.latitude) for row in rows],
        radius_nm * 1852,
    )
    features = []
    for row in rows:
        record = weather.get(row.icao)
        payload = _weather_out(record, now, settings) if record is not None else None
        features.append(
            AirportFeature(
                id=row.icao,
                geometry=AirportPoint(coordinates=(row.longitude, row.latitude)),
                properties=AirportFeatureProperties(
                    icao=row.icao,
                    iata=row.iata,
                    name=row["name"],
                    flight_category=payload.flight_category if payload else None,
                    freshness=payload.freshness if payload else "unknown",
                    nearby_aircraft=counts.get(row.icao, 0),
                    longitude=row.longitude,
                    latitude=row.latitude,
                ),
            )
        )
    return AirportMapOut(
        features=features,
        total=len(features),
        radius_nm=radius_nm,
        generated_at=now,
    )


@router.get("/airports/sources")
def aviation_sources(connection: Database, request: Request) -> AviationSourcesOut:
    settings = request.app.state.settings
    now = current_time(connection)
    states = _provider_states(connection)
    dataset = (
        connection.execute(
            select(datasets_table).order_by(datasets_table.c.updated_at.desc()).limit(1)
        )
        .mappings()
        .one_or_none()
    )
    coverage = collection_coverage(connection)
    used = connection.execute(
        select(func.count()).where(
            requests.c.provider == "adsb.lol",
            requests.c.requested_at > now - timedelta(hours=24),
        )
    ).scalar_one()
    return AviationSourcesOut(
        reference=(ReferenceDatasetOut.model_validate(dataset) if dataset else None),
        metar=_provider_status(settings, "metar", states.get("metar"), now),
        taf=_provider_status(settings, "taf", states.get("taf"), now),
        aircraft={
            **coverage,
            "provider": "adsb.lol",
            "quota_used": used,
            "quota_limit": settings.skyline_daily_budget,
            "poll_interval_seconds": settings.skyline_interval_seconds,
        },
        recent_minutes=settings.aviation_metar_recent_minutes,
        stale_minutes=settings.aviation_metar_stale_minutes,
        notes=[
            "Weather is read from persisted observations; the browser never "
            "contacts the provider.",
            "Cloud bases and ceilings are heights above ground level (AGL), "
            "not altitude above mean sea level.",
            "Wind directions and runway true headings share a true reference. "
            "Runway designators are magnetic and are not used for component "
            "calculations.",
            "Runway activity inference is experimental and is not official "
            "runway status.",
        ],
    )


@router.get("/airports/{icao}")
def airport_detail(
    connection: Database,
    request: Request,
    address: Annotated[str, Path(alias="icao", pattern=ICAO_PATTERN)],
    radius_nm: Annotated[int, Query()] = 10,
) -> AirportDetailOut:
    if radius_nm not in RADIUS_OPTIONS:
        raise HTTPException(422, "radius_nm must be one of 5, 10, 25 or 50")
    settings = request.app.state.settings
    icao = address.upper()
    airport = _airport(connection, icao)
    now = current_time(connection)
    weather = _latest_weather(connection, icao)
    taf = _latest_taf(connection, icao)
    provider = _provider_pair(connection, settings, now)["metar"]
    with_geometry = connection.execute(
        select(func.count())
        .select_from(runways_table)
        .where(
            runways_table.c.airport_icao == icao,
            runways_table.c.le_latitude.is_not(None),
            runways_table.c.le_longitude.is_not(None),
            runways_table.c.he_latitude.is_not(None),
            runways_table.c.he_longitude.is_not(None),
        )
    ).scalar_one()
    runway_count = connection.execute(
        select(func.count())
        .select_from(runways_table)
        .where(runways_table.c.airport_icao == icao)
    ).scalar_one()
    count = nearby_aircraft_counts(
        connection,
        [(airport.icao, airport.longitude, airport.latitude)],
        radius_nm * 1852,
    ).get(icao, 0)
    condition = _condition(
        airport, weather, taf, provider, count, radius_nm, now, settings
    )
    dataset = (
        connection.execute(
            select(datasets_table).order_by(datasets_table.c.updated_at.desc()).limit(1)
        )
        .mappings()
        .one_or_none()
    )
    traffic = traffic_summary(
        connection,
        airport.longitude,
        airport.latitude,
        radius_nm,
        now,
        now - timedelta(seconds=2 * settings.skyline_interval_seconds),
    )
    return AirportDetailOut(
        **condition.model_dump(),
        iso_region=airport.iso_region,
        scheduled_service=airport.scheduled_service,
        home_link=airport.home_link,
        wikipedia_link=airport.wikipedia_link,
        source=airport.source_name,
        source_url=(dataset.source_url if dataset else "https://ourairports.com/data/"),
        dataset_version=airport.dataset_version,
        retrieved_at=airport.retrieved_at,
        updated_at=airport.updated_at,
        runway_count=runway_count,
        runways_with_geometry=with_geometry,
        traffic=traffic,
    )


@router.get("/airports/{icao}/weather")
def airport_weather(
    connection: Database,
    request: Request,
    address: Annotated[str, Path(alias="icao", pattern=ICAO_PATTERN)],
) -> AirportWeatherOut:
    icao = address.upper()
    _airport(connection, icao)
    row = _latest_weather(connection, icao)
    if row is None:
        raise HTTPException(404, "No stored observation for this airport")
    return _weather_out(row, current_time(connection), request.app.state.settings)


@router.get("/airports/{icao}/weather/history")
def airport_weather_history(
    connection: Database,
    address: Annotated[str, Path(alias="icao", pattern=ICAO_PATTERN)],
    hours: Annotated[int, Query(ge=1, le=168)] = 24,
    limit: Annotated[int, Query(ge=10, le=1000)] = 500,
) -> WeatherHistoryOut:
    icao = address.upper()
    _airport(connection, icao)
    now = current_time(connection)
    rows = list(
        connection.execute(
            select(observations_table)
            .where(
                observations_table.c.icao == icao,
                observations_table.c.observation_time >= now - timedelta(hours=hours),
            )
            .order_by(observations_table.c.observation_time.desc())
            .limit(limit + 1)
        ).mappings()
    )
    truncated = len(rows) > limit
    selected = rows[:limit]
    return WeatherHistoryOut(
        icao=icao,
        hours=hours,
        observation_count=len(selected),
        points=[
            WeatherHistoryPoint(
                observation_time=row.observation_time,
                report_type=row.report_type,
                temperature_c=row.temperature_c,
                dewpoint_c=row.dewpoint_c,
                wind_direction_deg=row.wind_direction_deg,
                wind_speed_kt=row.wind_speed_kt,
                wind_gust_kt=row.wind_gust_kt,
                visibility_sm=row.visibility_sm,
                ceiling_ft_agl=row.ceiling_ft_agl,
                altimeter_hpa=row.altimeter_hpa,
                flight_category=row.flight_category,
                flight_category_source=row.flight_category_source,
            )
            for row in reversed(selected)
        ],
        truncated=truncated,
    )


@router.get("/airports/{icao}/forecast")
def airport_forecast(
    connection: Database,
    address: Annotated[str, Path(alias="icao", pattern=ICAO_PATTERN)],
) -> ForecastOut:
    icao = address.upper()
    _airport(connection, icao)
    row = _latest_taf(connection, icao)
    if row is None:
        raise HTTPException(404, "No stored forecast for this airport")
    return _forecast_out(row, current_time(connection))


def _runway_wind(
    runway_id: int,
    designation: str,
    end_ident: str,
    heading: float,
    weather,
) -> RunwayWindOut:
    components = wind_components(
        weather.wind_direction_deg if weather is not None else None,
        weather.wind_speed_kt if weather is not None else None,
        heading,
        weather.wind_gust_kt if weather is not None else None,
        variable=bool(
            weather is not None
            and weather.wind_variable_from_deg is not None
            and weather.wind_variable_to_deg is not None
        ),
    )
    crosswind = components.crosswind_kt
    return RunwayWindOut(
        runway_id=runway_id,
        designation=designation,
        runway_end=end_ident,
        heading_true_deg=heading,
        headwind_kt=components.headwind_kt,
        tailwind_kt=(
            None
            if components.headwind_kt is None
            else round(max(0.0, -components.headwind_kt), 2)
        ),
        crosswind_kt=crosswind,
        crosswind_side=(
            None
            if crosswind is None
            else "right"
            if crosswind > 0
            else "left"
            if crosswind < 0
            else None
        ),
        gust_headwind_kt=components.gust_headwind_kt,
        gust_crosswind_kt=components.gust_crosswind_kt,
        available=components.available,
        calm=components.calm,
        variable=components.variable,
        reason=components.reason,
    )


@router.get("/airports/{icao}/runways")
def airport_runways(
    connection: Database,
    request: Request,
    address: Annotated[str, Path(alias="icao", pattern=ICAO_PATTERN)],
) -> RunwaysOut:
    icao = address.upper()
    _airport(connection, icao)
    settings = request.app.state.settings
    now = current_time(connection)
    weather = _latest_weather(connection, icao)
    rows = list(
        connection.execute(
            select(runways_table)
            .where(runways_table.c.airport_icao == icao)
            .order_by(runways_table.c.designation)
        ).mappings()
    )
    items = []
    for row in rows:
        ends = [
            RunwayEndOut(
                ident=row[prefix + "_ident"],
                latitude=row[prefix + "_latitude"],
                longitude=row[prefix + "_longitude"],
                elevation_m=row[prefix + "_elevation_m"],
                heading_true_deg=row[prefix + "_heading_true_deg"],
                displaced_threshold_m=row[prefix + "_displaced_threshold_m"],
            )
            for prefix in ("le", "he")
        ]
        geometry_available = all(
            end.latitude is not None and end.longitude is not None for end in ends
        )
        components = [
            _runway_wind(
                row.id,
                row.designation,
                end.ident,
                end.heading_true_deg,
                weather,
            )
            for end in ends
            if end.ident is not None and end.heading_true_deg is not None
        ]
        items.append(
            RunwayOut(
                id=row.id,
                designation=row.designation,
                length_m=row.length_m,
                width_m=row.width_m,
                surface=row.surface,
                lighted=row.lighted,
                closed=row.closed,
                geometry_available=geometry_available,
                le=ends[0],
                he=ends[1],
                wind=components,
            )
        )
    return RunwaysOut(
        icao=icao,
        observation_time=weather.observation_time if weather else None,
        observation_age_seconds=(
            None
            if weather is None
            else max(0, int((now - weather.observation_time).total_seconds()))
        ),
        wind_direction_deg=weather.wind_direction_deg if weather else None,
        wind_speed_kt=weather.wind_speed_kt if weather else None,
        wind_gust_kt=weather.wind_gust_kt if weather else None,
        calm=bool(
            weather and weather.wind_speed_kt is not None and weather.wind_speed_kt == 0
        ),
        variable=bool(
            weather
            and weather.wind_speed_kt is not None
            and weather.wind_speed_kt > 0
            and (
                weather.wind_direction_deg is None
                or (
                    weather.wind_variable_from_deg is not None
                    and weather.wind_variable_to_deg is not None
                )
            )
        ),
        runways=items,
        notes=[
            "Components use the reported true wind direction and OurAirports "
            "true runway headings. Positive crosswind is from the right.",
            "Gust components use the reported gust speed separately; sustained "
            "speed is never replaced.",
            "This is a descriptive meteorological comparison, not a runway "
            "selection or operational suitability assessment.",
            "Freshness convention: recent up to "
            f"{settings.aviation_metar_recent_minutes} minutes, stale after "
            f"{settings.aviation_metar_stale_minutes} minutes.",
        ],
    )


@router.get("/airports/{icao}/traffic")
def airport_traffic(
    connection: Database,
    request: Request,
    address: Annotated[str, Path(alias="icao", pattern=ICAO_PATTERN)],
    radius_nm: Annotated[int, Query()] = 10,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    q: Annotated[str | None, Query(max_length=32)] = None,
    ground: Annotated[Literal["true", "false", "null"] | None, Query()] = None,
    sort: Annotated[
        Literal["distance", "altitude", "speed", "callsign"], Query()
    ] = "distance",
) -> AirportTrafficOut:
    if radius_nm not in RADIUS_OPTIONS:
        raise HTTPException(422, "radius_nm must be one of 5, 10, 25 or 50")
    icao = address.upper()
    airport = _airport(connection, icao)
    settings = request.app.state.settings
    now = current_time(connection)
    stale_before = now - timedelta(seconds=2 * settings.skyline_interval_seconds)
    summary = traffic_summary(
        connection, airport.longitude, airport.latitude, radius_nm, now, stale_before
    )
    rows, truncated = traffic_aircraft(
        connection,
        airport.longitude,
        airport.latitude,
        radius_nm,
        q=q,
        ground=ground,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    nearby = [
        NearbyAircraftOut(
            identifier=row["identifier"],
            callsign=row["callsign"],
            aircraft_type=row["aircraft_type"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            distance_nm=round(row["distance_nm"], 3),
            bearing_deg=_bearing_deg(
                airport.latitude,
                airport.longitude,
                row["latitude"],
                row["longitude"],
            ),
            barometric_altitude_m=row["barometric_altitude_m"],
            geometric_altitude_m=row["geometric_altitude_m"],
            ground_speed_mps=row["ground_speed_mps"],
            ground_track_deg=row["ground_track_deg"],
            vertical_rate_mps=row["vertical_rate_mps"],
            on_ground=row["on_ground"],
            observed_at=row["observed_at"],
            collected_at=row["collected_at"],
            age_seconds=max(0, int((now - row["observed_at"]).total_seconds())),
            stale=row["observed_at"] < stale_before,
            region=row["region"],
        )
        for row in rows
    ]
    coverage = collection_coverage(connection)
    history = airport_history_coverage(
        connection, airport.longitude, airport.latitude, radius_nm
    )
    return AirportTrafficOut(
        icao=icao,
        radius_nm=radius_nm,
        generated_at=now,
        summary=TrafficSummaryOut(**summary),
        aircraft=nearby,
        truncated=truncated,
        limit=limit,
        offset=offset,
        coverage=CoverageOut(
            **{
                **coverage,
                **history,
                "poll_interval_seconds": settings.skyline_interval_seconds,
            }
        ),
    )


@router.get("/airports/{icao}/traffic/history")
def airport_traffic_history(
    connection: Database,
    address: Annotated[str, Path(alias="icao", pattern=ICAO_PATTERN)],
    radius_nm: Annotated[int, Query()] = 10,
    hours: Annotated[int, Query(ge=1, le=168)] = 24,
    bucket_seconds: Annotated[int, Query(ge=300, le=86400)] = 3600,
    limit: Annotated[int, Query(ge=10, le=2000)] = 500,
) -> TrafficHistoryOut:
    if radius_nm not in RADIUS_OPTIONS:
        raise HTTPException(422, "radius_nm must be one of 5, 10, 25 or 50")
    icao = address.upper()
    airport = _airport(connection, icao)
    now = current_time(connection)
    points, truncated = traffic_history(
        connection,
        airport.longitude,
        airport.latitude,
        radius_nm,
        hours=hours,
        bucket_seconds=bucket_seconds,
        limit=limit,
        now=now,
    )
    expected = max(1, int(hours * 3600 / bucket_seconds))
    return TrafficHistoryOut(
        icao=icao,
        radius_nm=radius_nm,
        hours=hours,
        bucket_seconds=bucket_seconds,
        points=[TrafficBucketOut(**point) for point in points],
        truncated=truncated,
        expected_buckets=expected,
        empty_buckets=max(0, expected - len(points)),
        methodology=(
            "Counts distinct confirmed aircraft identifiers and recorded "
            "confirmed positions inside each time bucket, using geodesic "
            "distance from the airport. Overlapping monitoring regions are "
            "deduplicated by aircraft identifier. Empty buckets are missing "
            "collection coverage, not zero traffic. These are observed "
            "positions, not official airport traffic or movement counts."
        ),
    )


@router.get("/airports/{icao}/runway-inference")
def airport_runway_inference(
    connection: Database,
    request: Request,
    address: Annotated[str, Path(alias="icao", pattern=ICAO_PATTERN)],
    radius_nm: Annotated[int, Query(ge=1, le=10)] = 3,
    hours: Annotated[int, Query(ge=1, le=24)] = 6,
) -> RunwayInferenceOut:
    icao = address.upper()
    airport = _airport(connection, icao)
    now = current_time(connection)
    cutoff = now - timedelta(hours=hours)
    runway_rows = list(
        connection.execute(
            select(runways_table).where(runways_table.c.airport_icao == icao)
        ).mappings()
    )
    point = cast(
        func.ST_SetSRID(func.ST_MakePoint(airport.longitude, airport.latitude), 4326),
        Geography,
    )
    fix_rows = list(
        connection.execute(
            select(
                *[column for column in positions.c if column.name != "location"],
                func.ST_X(positions.c.location).label("longitude"),
                func.ST_Y(positions.c.location).label("latitude"),
            )
            .where(
                positions.c.observed_at >= cutoff,
                positions.c.on_ground.is_not(True),
                func.ST_DWithin(
                    cast(positions.c.location, Geography),
                    point,
                    radius_nm * 1852,
                ),
            )
            .order_by(positions.c.observed_at.desc())
            .limit(INFERENCE_FIX_LIMIT)
        ).mappings()
    )
    fixes = [
        Fix(
            identifier=row.identifier,
            callsign=row.callsign,
            latitude=row.latitude,
            longitude=row.longitude,
            observed_at=row.observed_at,
            track_deg=row.ground_track_deg,
            barometric_altitude_m=row.barometric_altitude_m,
            geometric_altitude_m=row.geometric_altitude_m,
            vertical_rate_mps=row.vertical_rate_mps,
            ground_speed_mps=row.ground_speed_mps,
            on_ground=row.on_ground,
        )
        # Keep the newest fixes when a busy six-hour window exceeds the bound,
        # then restore chronological order for the inference algorithm.
        for row in reversed(fix_rows)
    ]
    context = [
        RunwayContext(
            id=row.id,
            designation=row.designation,
            closed=row.closed,
            le=RunwayEndContext(
                ident=row.le_ident,
                latitude=row.le_latitude,
                longitude=row.le_longitude,
                elevation_m=row.le_elevation_m,
                heading_true_deg=row.le_heading_true_deg,
            ),
            he=RunwayEndContext(
                ident=row.he_ident,
                latitude=row.he_latitude,
                longitude=row.he_longitude,
                elevation_m=row.he_elevation_m,
                heading_true_deg=row.he_heading_true_deg,
            ),
        )
        for row in runway_rows
    ]
    others = [
        AirportContext(
            icao=row.icao,
            latitude=row.latitude,
            longitude=row.longitude,
            elevation_m=row.elevation_m,
        )
        for row in _airport_rows(connection)
        if row.icao != icao
    ]
    result = assess_runways(
        AirportContext(
            icao=icao,
            latitude=airport.latitude,
            longitude=airport.longitude,
            elevation_m=airport.elevation_m,
        ),
        context,
        fixes,
        now=now,
        hours=hours,
        radius_nm=radius_nm,
        generated_at=now,
        nearby_airports=others,
    )
    result["icao"] = icao
    result["observations_considered"] = len(fixes)
    result["truncated"] = len(fix_rows) >= INFERENCE_FIX_LIMIT
    return RunwayInferenceOut.model_validate(result)
