from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, literal, or_, select, text
from sqlalchemy.dialects.postgresql import distinct_on

from app.api_queries import Database, GeoJSONResponse, bounds, intersects_bounds
from app.collectors.adsb_lol import IDENTIFIER
from app.collectors.skyline import (
    BUDGET_WINDOW,
    aircraft,
    current_time,
    latest,
    positions,
    provider_state,
    quota_usage,
    region_snapshots,
    regions,
    requests,
)
from app.skyline_config import ATTRIBUTION, LICENSE_URL, ORIGIN, PROVIDER

router = APIRouter(prefix="/api/skyline", tags=["SKYLINE aviation"])
SLUG_PATTERN = r"^[a-z][a-z0-9-]{0,31}$"


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    region: str | None = Field(None, pattern=SLUG_PATTERN)
    bbox: str | None = Field(
        None,
        max_length=108,
        description="west,south,east,north in WGS84; west > east crosses the antimeridian",
    )
    min_altitude_m: float | None = Field(
        None, ge=-2000, le=50000, description="Minimum barometric altitude in meters"
    )
    max_altitude_m: float | None = Field(
        None, ge=-2000, le=50000, description="Maximum barometric altitude in meters"
    )
    min_speed_mps: float | None = Field(None, ge=0, le=800)
    max_speed_mps: float | None = Field(None, ge=0, le=800)
    q: str | None = Field(
        None,
        max_length=32,
        description="Case-insensitive literal substring of aircraft identifier, callsign, or type",
    )

    @model_validator(mode="after")
    def validate_range(self):
        for minimum, maximum in (
            (self.min_altitude_m, self.max_altitude_m),
            (self.min_speed_mps, self.max_speed_mps),
        ):
            if minimum is not None and maximum is not None and minimum > maximum:
                raise ValueError("minimum must not exceed maximum")
        if self.bbox is not None:
            bounds(self.bbox)
        return self


class PageFilters(Filters):
    limit: int = Field(50, ge=1, le=200)
    offset: int = Field(0, ge=0, le=10000)


class MapFilters(Filters):
    limit: int = Field(500, ge=1, le=1000)


class TrailFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: int = Field(6, ge=1, le=168)
    limit: int = Field(250, ge=1, le=1000)


class HistoryFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    region: str | None = Field(None, pattern=SLUG_PATTERN)
    hours: int = Field(24, ge=1, le=168)
    limit: int = Field(2000, ge=10, le=5000)


class SourceNotice(BaseModel):
    source: Literal["adsb.lol"] = PROVIDER
    source_url: str = ORIGIN
    attribution: str = ATTRIBUTION
    license_url: str = LICENSE_URL


class Position(BaseModel):
    identifier: str
    latitude: float
    longitude: float
    observed_at: datetime
    collected_at: datetime
    callsign: str | None
    aircraft_type: str | None
    position_source: str | None
    barometric_altitude_m: float | None
    geometric_altitude_m: float | None
    ground_speed_mps: float | None
    ground_track_deg: float | None
    vertical_rate_mps: float | None
    vertical_rate_source: Literal["barometric", "geometric"] | None
    on_ground: bool | None


class RegionalPosition(Position):
    region: str
    stale: bool


class RegionStatus(BaseModel):
    slug: str
    name: str
    latitude: float
    longitude: float
    radius_nm: int
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    source_generated_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    last_invalid_count: int | None
    freshness: Literal["paused", "waiting", "fresh", "stale"]


class RegionList(SourceNotice):
    regions: list[RegionStatus]


class AircraftPage(SourceNotice):
    items: list[RegionalPosition]
    total: int
    limit: int
    offset: int


class Point(BaseModel):
    type: Literal["Point"] = "Point"
    coordinates: tuple[float, float]


class Feature(BaseModel):
    type: Literal["Feature"] = "Feature"
    id: str
    geometry: Point
    properties: RegionalPosition


class AircraftMap(SourceNotice):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[Feature]
    total: int
    truncated: bool


class AircraftDetail(SourceNotice):
    identifier: str
    first_collected_at: datetime
    last_collected_at: datetime
    latest_position: Position
    active_regions: list[str]
    stale: bool


class Trail(SourceNotice):
    identifier: str
    points: list[Position]
    truncated: bool


class TrafficSummary(SourceNotice):
    region: str | None
    total: int
    airborne: int
    on_ground: int
    ground_status_unknown: int
    stale: int


class HistoryPoint(BaseModel):
    collected_at: datetime
    total: int
    airborne: int
    on_ground: int
    ground_status_unknown: int
    regions: int


class TrafficHistory(SourceNotice):
    region: str | None
    hours: int
    bucket_seconds: int | None
    monitored_regions: int
    points: list[HistoryPoint]
    truncated: bool


class SourceHealth(RegionList):
    enabled: bool
    state: Literal[
        "paused", "cooldown", "quota_exhausted", "waiting", "fresh", "degraded", "stale"
    ]
    last_success_at: datetime | None
    poll_interval_seconds: int
    freshness_threshold_seconds: int
    retention_days: int
    quota_limit: int
    quota_used: int
    quota_remaining: int
    quota_window_seconds: int = 86400
    next_request_at: datetime | None
    cooldown_until: datetime | None


def freshness_cutoff(request: Request, now: datetime) -> datetime:
    return now - timedelta(
        seconds=2 * request.app.state.settings.skyline_interval_seconds
    )


def region_stale(request: Request, now: datetime):
    cutoff = freshness_cutoff(request, now)
    return or_(
        not request.app.state.settings.skyline_enabled,
        regions.c.last_error.is_not(None),
        regions.c.last_success_at.is_(None),
        regions.c.last_success_at < cutoff,
        regions.c.source_generated_at.is_(None),
        regions.c.source_generated_at < cutoff,
    )


def active_regions(
    connection: Database, request: Request, now: datetime
) -> list[RegionStatus]:
    cutoff = freshness_cutoff(request, now)
    rows = connection.execute(
        select(regions).where(regions.c.enabled.is_(True)).order_by(regions.c.slug)
    ).mappings()
    result = []
    for row in rows:
        state = "fresh"
        if not request.app.state.settings.skyline_enabled:
            state = "paused"
        elif (
            row.last_error
            or (row.last_success_at and row.last_success_at < cutoff)
            or (row.source_generated_at and row.source_generated_at < cutoff)
        ):
            state = "stale"
        elif row.last_success_at is None:
            state = "waiting"
        result.append(RegionStatus.model_validate({**row, "freshness": state}))
    return result


def position_columns():
    return [column for column in positions.c if column.name != "location"] + [
        func.ST_X(positions.c.location).label("longitude"),
        func.ST_Y(positions.c.location).label("latitude"),
    ]


def filtered_latest(filters: Filters, connection: Database, request: Request):
    if (
        filters.region
        and connection.execute(
            select(regions.c.slug).where(
                regions.c.enabled.is_(True), regions.c.slug == filters.region
            )
        ).scalar_one_or_none()
        is None
    ):
        raise HTTPException(404, "Monitoring region not found")

    now = current_time(connection)
    stale = or_(
        region_stale(request, now),
        positions.c.observed_at < freshness_cutoff(request, now),
    )
    candidates = (
        select(
            *position_columns(),
            positions.c.location,
            regions.c.slug.label("region"),
            stale.label("stale"),
        )
        .select_from(
            latest.join(regions, latest.c.region_slug == regions.c.slug).join(
                positions,
                (latest.c.identifier == positions.c.identifier)
                & (latest.c.observed_at == positions.c.observed_at),
            )
        )
        .where(regions.c.enabled.is_(True))
    )
    if filters.region:
        candidates = candidates.where(regions.c.slug == filters.region)
    else:
        # One result per aircraft across overlapping regions; an equal fix from a fresher region wins.
        candidates = candidates.ext(distinct_on(positions.c.identifier)).order_by(
            positions.c.identifier,
            positions.c.observed_at.desc(),
            stale,
            regions.c.slug,
        )

    current = candidates.subquery()
    predicates = []
    if filters.bbox:
        predicates.append(intersects_bounds(current.c.location, filters.bbox))
    for column, minimum, maximum in (
        (
            current.c.barometric_altitude_m,
            filters.min_altitude_m,
            filters.max_altitude_m,
        ),
        (current.c.ground_speed_mps, filters.min_speed_mps, filters.max_speed_mps),
    ):
        if minimum is not None:
            predicates.append(column >= minimum)
        if maximum is not None:
            predicates.append(column <= maximum)
    if filters.q and (term := filters.q.strip()):
        predicates.append(
            or_(
                *(
                    column.icontains(term, autoescape=True)
                    for column in (
                        current.c.identifier,
                        current.c.callsign,
                        current.c.aircraft_type,
                    )
                )
            )
        )
    return (
        select(*(column for column in current.c if column.name != "location"))
        .where(*predicates)
        .subquery()
    )


@router.get("/regions")
def list_regions(connection: Database, request: Request) -> RegionList:
    return RegionList(
        regions=active_regions(connection, request, current_time(connection))
    )


@router.get("/aircraft")
def list_aircraft(
    filters: Annotated[PageFilters, Query()], connection: Database, request: Request
) -> AircraftPage:
    result = filtered_latest(filters, connection, request)
    total = connection.execute(select(func.count()).select_from(result)).scalar_one()
    rows = connection.execute(
        select(result)
        .order_by(result.c.observed_at.desc(), result.c.identifier)
        .limit(filters.limit)
        .offset(filters.offset)
    ).mappings()
    return AircraftPage(
        items=[RegionalPosition.model_validate(row) for row in rows],
        total=total,
        limit=filters.limit,
        offset=filters.offset,
    )


@router.get("/geojson", response_class=GeoJSONResponse)
def map_aircraft(
    filters: Annotated[MapFilters, Query()], connection: Database, request: Request
) -> AircraftMap:
    result = filtered_latest(filters, connection, request)
    total = connection.execute(select(func.count()).select_from(result)).scalar_one()
    rows = connection.execute(
        select(result)
        .order_by(result.c.observed_at.desc(), result.c.identifier)
        .limit(filters.limit)
    ).mappings()
    items = [RegionalPosition.model_validate(row) for row in rows]
    return AircraftMap(
        features=[
            Feature(
                id=item.identifier,
                geometry=Point(coordinates=(item.longitude, item.latitude)),
                properties=item,
            )
            for item in items
        ],
        total=total,
        truncated=total > len(items),
    )


def aircraft_identifier(
    address: Annotated[str, Path(min_length=6, max_length=7)],
) -> str:
    value = address.lower()
    if not IDENTIFIER.fullmatch(value):
        raise HTTPException(422, "Invalid aircraft identifier")
    return value


@router.get("/aircraft/{address}")
def aircraft_details(
    address: Annotated[str, Path(min_length=6, max_length=7)],
    connection: Database,
    request: Request,
) -> AircraftDetail:
    identifier = aircraft_identifier(address)
    identity = (
        connection.execute(select(aircraft).where(aircraft.c.identifier == identifier))
        .mappings()
        .one_or_none()
    )
    point = (
        connection.execute(
            select(*position_columns())
            .where(positions.c.identifier == identifier)
            .order_by(positions.c.observed_at.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    if identity is None or point is None:
        raise HTTPException(404, "Aircraft not found")
    now = current_time(connection)
    memberships = list(
        connection.execute(
            select(regions.c.slug, region_stale(request, now).label("stale"))
            .select_from(latest.join(regions, latest.c.region_slug == regions.c.slug))
            .where(
                latest.c.identifier == identifier,
                latest.c.observed_at == point.observed_at,
                regions.c.enabled.is_(True),
            )
            .order_by(regions.c.slug)
        )
    )
    return AircraftDetail.model_validate(
        {
            **identity,
            "latest_position": point,
            "active_regions": [row.slug for row in memberships],
            "stale": point.observed_at < freshness_cutoff(request, now)
            or all(row.stale for row in memberships),
        }
    )


@router.get("/aircraft/{address}/trail")
def aircraft_trail(
    address: Annotated[str, Path(min_length=6, max_length=7)],
    filters: Annotated[TrailFilters, Query()],
    connection: Database,
) -> Trail:
    identifier = aircraft_identifier(address)
    if (
        connection.execute(
            select(aircraft.c.identifier).where(aircraft.c.identifier == identifier)
        ).scalar_one_or_none()
        is None
    ):
        raise HTTPException(404, "Aircraft not found")
    rows = list(
        connection.execute(
            select(*position_columns())
            .where(
                positions.c.identifier == identifier,
                positions.c.observed_at
                >= current_time(connection) - timedelta(hours=filters.hours),
            )
            .order_by(positions.c.observed_at.desc())
            .limit(filters.limit + 1)
        ).mappings()
    )
    return Trail(
        identifier=identifier,
        points=[
            Position.model_validate(row) for row in reversed(rows[: filters.limit])
        ],
        truncated=len(rows) > filters.limit,
    )


@router.get("/summary")
def traffic_summary(
    filters: Annotated[Filters, Query()], connection: Database, request: Request
) -> TrafficSummary:
    result = filtered_latest(filters, connection, request)
    row = (
        connection.execute(
            select(
                func.count().label("total"),
                func.count().filter(result.c.on_ground.is_(False)).label("airborne"),
                func.count().filter(result.c.on_ground.is_(True)).label("on_ground"),
                func.count()
                .filter(result.c.on_ground.is_(None))
                .label("ground_status_unknown"),
                func.count().filter(result.c.stale).label("stale"),
            ).select_from(result)
        )
        .mappings()
        .one()
    )
    return TrafficSummary.model_validate({**row, "region": filters.region})


@router.get("/history")
def traffic_history(
    filters: Annotated[HistoryFilters, Query()],
    connection: Database,
    request: Request,
) -> TrafficHistory:
    if (
        filters.region
        and connection.execute(
            select(regions.c.slug).where(
                regions.c.enabled.is_(True), regions.c.slug == filters.region
            )
        ).scalar_one_or_none()
        is None
    ):
        raise HTTPException(404, "Monitoring region not found")
    cutoff = current_time(connection) - timedelta(hours=filters.hours)
    monitored_regions = connection.execute(
        select(func.count()).select_from(regions).where(regions.c.enabled.is_(True))
    ).scalar_one()
    bucket_seconds = None
    if filters.region:
        rows = list(
            connection.execute(
                select(
                    region_snapshots.c.collected_at,
                    region_snapshots.c.total,
                    region_snapshots.c.airborne,
                    region_snapshots.c.on_ground,
                    region_snapshots.c.ground_status_unknown,
                    literal(1).label("regions"),
                )
                .where(
                    region_snapshots.c.region_slug == filters.region,
                    region_snapshots.c.collected_at >= cutoff,
                )
                .order_by(region_snapshots.c.collected_at.desc())
                .limit(filters.limit + 1)
            ).mappings()
        )
        truncated = len(rows) > filters.limit
        points = [
            HistoryPoint.model_validate(row) for row in reversed(rows[: filters.limit])
        ]
    else:
        # Regions are collected independently, so combine the newest snapshot per
        # enabled region within each configured collection interval.
        bucket_seconds = request.app.state.settings.skyline_interval_seconds
        interval = text("make_interval(secs => :bucket_seconds)").bindparams(
            bucket_seconds=bucket_seconds
        )
        bucket = func.date_bin(
            interval,
            region_snapshots.c.collected_at,
            text("TIMESTAMPTZ '2000-01-01 00:00:00+00'"),
        ).label("bucket")
        newest = (
            select(
                region_snapshots.c.region_slug,
                bucket,
                region_snapshots.c.collected_at,
                region_snapshots.c.total,
                region_snapshots.c.airborne,
                region_snapshots.c.on_ground,
                region_snapshots.c.ground_status_unknown,
            )
            .select_from(
                region_snapshots.join(
                    regions, region_snapshots.c.region_slug == regions.c.slug
                )
            )
            .where(
                region_snapshots.c.collected_at >= cutoff,
                regions.c.enabled.is_(True),
            )
            .ext(distinct_on(region_snapshots.c.region_slug, bucket))
            .order_by(
                region_snapshots.c.region_slug,
                bucket,
                region_snapshots.c.collected_at.desc(),
            )
            .subquery()
        )
        rows = list(
            connection.execute(
                select(
                    newest.c.bucket.label("collected_at"),
                    func.sum(newest.c.total).label("total"),
                    func.sum(newest.c.airborne).label("airborne"),
                    func.sum(newest.c.on_ground).label("on_ground"),
                    func.sum(newest.c.ground_status_unknown).label(
                        "ground_status_unknown"
                    ),
                    func.count(newest.c.region_slug).label("regions"),
                )
                .group_by(newest.c.bucket)
                .order_by(newest.c.bucket.desc())
                .limit(filters.limit + 1)
            ).mappings()
        )
        truncated = len(rows) > filters.limit
        points = [
            HistoryPoint.model_validate(row) for row in reversed(rows[: filters.limit])
        ]
    return TrafficHistory(
        region=filters.region,
        hours=filters.hours,
        bucket_seconds=bucket_seconds,
        monitored_regions=monitored_regions,
        points=points,
        truncated=truncated,
    )


@router.get("/source")
def source_health(connection: Database, request: Request) -> SourceHealth:
    settings = request.app.state.settings
    now = current_time(connection)
    used, oldest = quota_usage(connection, now)
    cooldown = connection.execute(
        select(provider_state.c.cooldown_until).where(
            provider_state.c.provider == PROVIDER
        )
    ).scalar_one()
    cooldown = cooldown if cooldown and cooldown > now else None
    # If an operator lowers the budget, more than one reservation may need to expire.
    if used > settings.skyline_daily_budget and oldest is not None:
        oldest = connection.execute(
            select(requests.c.requested_at)
            .where(
                requests.c.provider == PROVIDER,
                requests.c.requested_at > now - BUDGET_WINDOW,
            )
            .order_by(requests.c.requested_at)
            .offset(used - settings.skyline_daily_budget)
            .limit(1)
        ).scalar_one_or_none()
    budget_blocked_until = (
        oldest + BUDGET_WINDOW
        if oldest and used >= settings.skyline_daily_budget
        else None
    )
    next_request_at = max(
        (value for value in (cooldown, budget_blocked_until) if value), default=None
    )
    states = active_regions(connection, request, now)
    if not settings.skyline_enabled:
        state = "paused"
    elif cooldown:
        state = "cooldown"
    elif budget_blocked_until:
        state = "quota_exhausted"
    elif not states or all(region.freshness == "waiting" for region in states):
        state = "waiting"
    elif all(region.freshness == "fresh" for region in states):
        state = "fresh"
    elif all(region.freshness == "stale" for region in states):
        state = "stale"
    else:
        state = "degraded"
    return SourceHealth(
        regions=states,
        enabled=settings.skyline_enabled,
        state=state,
        last_success_at=max(
            (region.last_success_at for region in states if region.last_success_at),
            default=None,
        ),
        poll_interval_seconds=settings.skyline_interval_seconds,
        freshness_threshold_seconds=2 * settings.skyline_interval_seconds,
        retention_days=settings.skyline_retention_days,
        quota_limit=settings.skyline_daily_budget,
        quota_used=used,
        quota_remaining=max(0, settings.skyline_daily_budget - used),
        next_request_at=next_request_at,
        cooldown_until=cooldown,
    )
