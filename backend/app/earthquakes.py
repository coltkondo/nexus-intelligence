import math
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, func, or_, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.collectors.usgs import USGS_ORIGIN, USGS_SOURCE
from app.models import CollectionState, Earthquake

router = APIRouter(prefix="/api/earthquakes", tags=["ATLAS earthquakes"])
events = Earthquake.__table__


def bounds(value: str) -> tuple[float, float, float, float]:
    try:
        west, south, east, north = (float(item) for item in value.split(","))
    except ValueError as error:
        raise ValueError("bbox must be west,south,east,north") from error
    if not all(map(math.isfinite, (west, south, east, north))) or not (
        -180 <= west <= 180
        and -180 <= east <= 180
        and west != east
        and -90 <= south < north <= 90
    ):
        raise ValueError("bbox must have valid longitude and increasing latitude edges")
    return west, south, east, north


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: AwareDatetime | None = Field(
        None, description="Inclusive occurrence timestamp, defaults to 24h before end"
    )
    end: AwareDatetime | None = Field(
        None, description="Exclusive occurrence timestamp, defaults to now"
    )
    min_magnitude: float | None = Field(None, ge=-10, le=15)
    max_magnitude: float | None = Field(None, ge=-10, le=15)
    min_depth: float | None = Field(
        None, ge=-20, le=1000, description="Minimum depth in kilometers"
    )
    max_depth: float | None = Field(
        None, ge=-20, le=1000, description="Maximum depth in kilometers"
    )
    bbox: str | None = Field(
        None,
        max_length=108,
        description="west,south,east,north in WGS84; west > east crosses the antimeridian",
    )
    q: str | None = Field(
        None,
        max_length=100,
        description="Case-insensitive literal substring of event title, place, or source ID",
    )

    def window(self) -> tuple[datetime, datetime]:
        end = self.end.astimezone(UTC) if self.end else datetime.now(UTC)
        start = self.start.astimezone(UTC) if self.start else end - timedelta(days=1)
        return start, end

    @model_validator(mode="after")
    def validate_filters(self):
        if any(
            value is not None and not 1900 <= value.year <= 2100
            for value in (self.start, self.end)
        ):
            raise ValueError("timestamps must be between 1900 and 2100")
        start, end = self.window()
        if not timedelta(0) < end - start <= timedelta(days=90):
            raise ValueError("time range must be positive and no longer than 90 days")
        for minimum, maximum, name in (
            (self.min_magnitude, self.max_magnitude, "magnitude"),
            (self.min_depth, self.max_depth, "depth"),
        ):
            if minimum is not None and maximum is not None and minimum > maximum:
                raise ValueError(f"minimum {name} must not exceed maximum")
        if self.bbox is not None:
            bounds(self.bbox)
        return self


class ListFilters(Filters):
    limit: int = Field(50, ge=1, le=200)
    offset: int = Field(0, ge=0, le=10000)


class MapFilters(Filters):
    limit: int = Field(2000, ge=1, le=2000)


class Window(BaseModel):
    start: datetime
    end: datetime


class Event(BaseModel):
    id: int
    source_event_id: str
    source_name: str
    event_type: str
    title: str
    place: str | None
    longitude: float
    latitude: float
    magnitude: float | None
    depth_km: float | None
    occurred_at: datetime
    source_updated_at: datetime | None
    first_observed_at: datetime
    last_observed_at: datetime
    source_url: str


class Detail(Event):
    source_metadata: dict[str, str | int | float]


class EventPage(BaseModel):
    items: list[Event]
    total: int
    limit: int
    offset: int
    window: Window


class Point(BaseModel):
    type: Literal["Point"] = "Point"
    coordinates: tuple[float, float]


class MapProperties(BaseModel):
    title: str
    magnitude: float | None
    occurred_at: datetime


class Feature(BaseModel):
    type: Literal["Feature"] = "Feature"
    id: int
    geometry: Point
    properties: MapProperties


class FeatureCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[Feature]
    total: int
    truncated: bool
    window: Window


class GeoJSONResponse(JSONResponse):
    media_type = "application/geo+json"


class Summary(BaseModel):
    window: Window
    total: int
    first_matching_at: datetime | None
    last_matching_at: datetime | None
    magnitude_bins: dict[str, int]
    depth_count: int
    depth_mean_km: float | None
    depth_min_km: float | None
    depth_max_km: float | None


class SourceStatus(BaseModel):
    source_name: str = USGS_SOURCE
    source_url: str = USGS_ORIGIN
    enabled: bool
    state: Literal["waiting", "fresh", "stale", "paused"]
    poll_interval_seconds: int
    freshness_threshold_seconds: int
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    feed_generated_at: datetime | None = None
    consecutive_failures: int = 0
    total_failures: int = 0
    last_error: str | None = None
    last_event_count: int | None = None
    last_invalid_count: int | None = None
    retained_count: int
    first_retained_at: datetime | None
    last_retained_at: datetime | None


def get_connection(request: Request) -> Iterator[Connection]:
    try:
        with request.app.state.engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            with connection.begin():
                connection.execute(text("SET TRANSACTION READ ONLY"))
                connection.execute(text("SET LOCAL statement_timeout = '5s'"))
                yield connection
    except SQLAlchemyError as error:
        raise HTTPException(503, "Earthquake storage is unavailable") from error


Database = Annotated[Connection, Depends(get_connection)]


def predicates(filters: Filters, window: Window):
    result = [events.c.occurred_at >= window.start, events.c.occurred_at < window.end]
    for column, minimum, maximum in (
        (events.c.magnitude, filters.min_magnitude, filters.max_magnitude),
        (events.c.depth_km, filters.min_depth, filters.max_depth),
    ):
        if minimum is not None:
            result.append(column >= minimum)
        if maximum is not None:
            result.append(column <= maximum)
    if filters.bbox:
        west, south, east, north = bounds(filters.bbox)
        boxes = [(west, east)] if west < east else [(west, 180), (-180, east)]
        result.append(
            or_(
                *(
                    func.ST_Intersects(
                        events.c.location,
                        func.ST_MakeEnvelope(left, south, right, north, 4326),
                    )
                    for left, right in boxes
                )
            )
        )
    if filters.q and (search := filters.q.strip()):
        result.append(
            or_(
                *(
                    column.icontains(search, autoescape=True)
                    for column in (
                        events.c.title,
                        events.c.place,
                        events.c.source_event_id,
                    )
                )
            )
        )
    return result


def event_columns():
    return [
        column
        for column in events.c
        if column.name not in {"location", "source_metadata"}
    ] + [
        func.ST_X(events.c.location).label("longitude"),
        func.ST_Y(events.c.location).label("latitude"),
    ]


def selected_window(filters: Filters) -> Window:
    start, end = filters.window()
    return Window(start=start, end=end)


@router.get("")
def list_events(
    filters: Annotated[ListFilters, Query()], connection: Database
) -> EventPage:
    """List retained observations, newest first, with an exact filtered count."""
    window = selected_window(filters)
    where = predicates(filters, window)
    total = connection.execute(
        select(func.count()).select_from(events).where(*where)
    ).scalar_one()
    rows = connection.execute(
        select(*event_columns())
        .where(*where)
        .order_by(events.c.occurred_at.desc(), events.c.id.desc())
        .limit(filters.limit)
        .offset(filters.offset)
    ).mappings()
    return EventPage(
        items=[Event.model_validate(row) for row in rows],
        total=total,
        limit=filters.limit,
        offset=filters.offset,
        window=window,
    )


@router.get("/geojson", response_class=GeoJSONResponse)
def map_events(
    filters: Annotated[MapFilters, Query()], connection: Database
) -> FeatureCollection:
    """Return bounded WGS84 points in longitude, latitude order."""
    window = selected_window(filters)
    where = predicates(filters, window)
    rows = connection.execute(
        select(
            events.c.id,
            events.c.title,
            events.c.magnitude,
            events.c.occurred_at,
            func.ST_X(events.c.location).label("longitude"),
            func.ST_Y(events.c.location).label("latitude"),
        )
        .where(*where)
        .order_by(events.c.occurred_at.desc(), events.c.id.desc())
        .limit(filters.limit)
    ).mappings()
    features = [
        Feature(
            id=row.id,
            geometry=Point(coordinates=(row.longitude, row.latitude)),
            properties=MapProperties.model_validate(row),
        )
        for row in rows
    ]
    total = connection.execute(
        select(func.count()).select_from(events).where(*where)
    ).scalar_one()
    return FeatureCollection(
        features=features, total=total, truncated=total > len(features), window=window
    )


@router.get("/summary")
def summarize_events(
    filters: Annotated[Filters, Query()], connection: Database
) -> Summary:
    """Summarize the full filtered set over the requested occurrence window."""
    window = selected_window(filters)
    mag = events.c.magnitude
    depth = events.c.depth_km
    checks = {
        "below_2": mag < 2,
        "2_to_4": (mag >= 2) & (mag < 4),
        "4_to_6": (mag >= 4) & (mag < 6),
        "6_and_above": mag >= 6,
        "unknown": mag.is_(None),
    }
    row = (
        connection.execute(
            select(
                func.count().label("total"),
                func.min(events.c.occurred_at).label("first_matching_at"),
                func.max(events.c.occurred_at).label("last_matching_at"),
                func.count(depth).label("depth_count"),
                func.avg(depth).label("depth_mean_km"),
                func.min(depth).label("depth_min_km"),
                func.max(depth).label("depth_max_km"),
                *(
                    func.count().filter(check).label(label)
                    for label, check in checks.items()
                ),
            ).where(*predicates(filters, window))
        )
        .mappings()
        .one()
    )
    return Summary.model_validate(
        {
            **row,
            "window": window,
            "magnitude_bins": {label: row[label] for label in checks},
        }
    )


@router.get("/source")
def source_health(request: Request, connection: Database) -> SourceStatus:
    """USGS collection progress, freshness and local archive coverage."""
    settings = request.app.state.settings
    row = (
        connection.execute(
            select(CollectionState.__table__).where(
                CollectionState.source_name == USGS_SOURCE
            )
        )
        .mappings()
        .one_or_none()
    )
    coverage = (
        connection.execute(
            select(
                func.count().label("retained_count"),
                func.min(events.c.occurred_at).label("first_retained_at"),
                func.max(events.c.occurred_at).label("last_retained_at"),
            ).where(events.c.source_name == USGS_SOURCE)
        )
        .mappings()
        .one()
    )
    threshold = 3 * settings.usgs_interval_seconds
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=threshold)
    if not settings.usgs_enabled:
        state = "paused"
    elif row is None or row.last_attempt_at is None:
        state = "waiting"
    elif (
        row.last_error
        or (row.last_success_at or row.last_attempt_at) < cutoff
        or (
            row.feed_generated_at
            and not cutoff <= row.feed_generated_at <= now + timedelta(minutes=5)
        )
    ):
        state = "stale"
    elif row.last_success_at is None:
        state = "waiting"
    else:
        state = "fresh"
    return SourceStatus.model_validate(
        {
            **(row or {}),
            **coverage,
            "state": state,
            "enabled": settings.usgs_enabled,
            "poll_interval_seconds": settings.usgs_interval_seconds,
            "freshness_threshold_seconds": threshold,
        }
    )


@router.get("/{event_id}")
def event_details(
    event_id: Annotated[int, Path(ge=1, le=9223372036854775807)], connection: Database
) -> Detail:
    """Read a retained observation and its normalized USGS metadata."""
    row = (
        connection.execute(
            select(*event_columns(), events.c.source_metadata).where(
                events.c.id == event_id
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "Earthquake not found")
    return Detail.model_validate(row)
