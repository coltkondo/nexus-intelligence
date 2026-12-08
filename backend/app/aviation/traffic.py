"""Airport proximity, observed traffic aggregation and coverage queries."""

from datetime import datetime, timedelta
from typing import Literal

from geoalchemy2 import Geography
from sqlalchemy import (
    Float,
    String,
    cast,
    column,
    func,
    literal,
    or_,
    select,
    text,
    values,
)
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.aviation.models import Airport
from app.skyline_models import (
    SkylineLatest,
    SkylinePosition,
    SkylineRegion,
)

airports = Airport.__table__
positions = SkylinePosition.__table__
latest = SkylineLatest.__table__
regions = SkylineRegion.__table__
NAUTICAL_MILES_TO_METERS = 1852.0
MAX_RADIUS_NM = 50
MAX_AIRCRAFT = 500
Sort = Literal["distance", "altitude", "speed", "callsign"]


def airport_columns():
    return [column for column in airports.c if column.name != "location"] + [
        func.ST_X(airports.c.location).label("longitude"),
        func.ST_Y(airports.c.location).label("latitude"),
    ]


def airport_by_icao(connection: Session, icao: str):
    return (
        connection.execute(select(*airport_columns()).where(airports.c.icao == icao))
        .mappings()
        .one_or_none()
    )


def airport_point(longitude: float, latitude: float):
    return func.ST_SetSRID(func.ST_MakePoint(longitude, latitude), 4326)


def geography_distance(longitude: float, latitude: float):
    return func.ST_Distance(
        cast(positions.c.location, Geography),
        cast(airport_point(longitude, latitude), Geography),
    )


def within_radius(location_column, longitude: float, latitude: float, radius_m: float):
    return func.ST_DWithin(
        cast(location_column, Geography),
        cast(airport_point(longitude, latitude), Geography),
        radius_m,
    )


def latest_positions():
    """Newest confirmed fix per aircraft across overlapping regions.

    Positions are only ever written from confirmed provider fixes. Client
    motion estimates are never persisted, so they cannot enter this query.
    """
    return (
        select(
            *[column for column in positions.c if column.name != "location"],
            func.ST_X(positions.c.location).label("longitude"),
            func.ST_Y(positions.c.location).label("latitude"),
            positions.c.location.label("location"),
            regions.c.slug.label("region"),
        )
        .select_from(
            latest.join(
                positions,
                (latest.c.identifier == positions.c.identifier)
                & (latest.c.observed_at == positions.c.observed_at),
            ).join(regions, latest.c.region_slug == regions.c.slug)
        )
        .where(regions.c.enabled.is_(True))
        .ext(distinct_on(positions.c.identifier))
        .order_by(positions.c.identifier, positions.c.observed_at.desc())
        .subquery()
    )


def nearby_aircraft_counts(
    connection: Session,
    points: list[tuple[str, float, float]],
    radius_m: float,
) -> dict[str, int]:
    if not points:
        return {}
    airport_points = values(
        column("icao", String),
        column("longitude", Float),
        column("latitude", Float),
        name="airport_points",
    ).data(points)
    current = latest_positions()
    rows = connection.execute(
        select(airport_points.c.icao, func.count().label("nearby"))
        .select_from(
            airport_points.join(
                current,
                func.ST_DWithin(
                    cast(current.c.location, Geography),
                    cast(
                        func.ST_SetSRID(
                            func.ST_MakePoint(
                                airport_points.c.longitude,
                                airport_points.c.latitude,
                            ),
                            4326,
                        ),
                        Geography,
                    ),
                    literal(radius_m),
                ),
            )
        )
        .group_by(airport_points.c.icao)
    )
    return {row.icao: row.nearby for row in rows}


def traffic_summary(
    connection: Session,
    longitude: float,
    latitude: float,
    radius_nm: int,
    now: datetime,
    stale_before: datetime,
) -> dict:
    current = latest_positions()
    window = (
        select(current)
        .where(
            within_radius(
                current.c.location,
                longitude,
                latitude,
                radius_nm * NAUTICAL_MILES_TO_METERS,
            )
        )
        .subquery()
    )
    row = (
        connection.execute(
            select(
                func.count().label("total"),
                func.count().filter(window.c.on_ground.is_(False)).label("airborne"),
                func.count().filter(window.c.on_ground.is_(True)).label("on_ground"),
                func.count()
                .filter(window.c.on_ground.is_(None))
                .label("ground_status_unknown"),
                func.count().filter(window.c.observed_at < stale_before).label("stale"),
                func.count()
                .filter(window.c.observed_at >= stale_before)
                .label("fresh"),
            ).select_from(window)
        )
        .mappings()
        .one()
    )
    coverage = (
        connection.execute(
            select(
                func.min(positions.c.observed_at).label("first_observed_at"),
                func.max(positions.c.observed_at).label("last_observed_at"),
                func.count().label("observation_count"),
            ).where(
                positions.c.observed_at >= now - timedelta(days=7),
                within_radius(
                    positions.c.location,
                    longitude,
                    latitude,
                    radius_nm * NAUTICAL_MILES_TO_METERS,
                ),
            )
        )
        .mappings()
        .one()
    )
    return {
        **row,
        "radius_nm": radius_nm,
        **coverage,
    }


def traffic_aircraft(
    connection: Session,
    longitude: float,
    latitude: float,
    radius_nm: int,
    *,
    q: str | None,
    ground: str | None,
    sort: str,
    limit: int,
    offset: int = 0,
) -> tuple[list[dict], bool]:
    current = latest_positions()
    distance = within_radius(
        current.c.location,
        longitude,
        latitude,
        radius_nm * NAUTICAL_MILES_TO_METERS,
    )
    query = select(
        *[column for column in current.c if column.name != "location"],
        (
            func.ST_Distance(
                cast(current.c.location, Geography),
                cast(airport_point(longitude, latitude), Geography),
            )
            / literal(NAUTICAL_MILES_TO_METERS)
        ).label("distance_nm"),
    ).where(distance)
    if q and (term := q.strip()):
        query = query.where(
            or_(
                *(
                    current.c[field].icontains(term, autoescape=True)
                    for field in ("identifier", "callsign", "aircraft_type")
                )
            )
        )
    if ground == "true":
        query = query.where(current.c.on_ground.is_(True))
    elif ground == "false":
        query = query.where(current.c.on_ground.is_(False))
    elif ground == "null":
        query = query.where(current.c.on_ground.is_(None))
    if sort == "callsign":
        query = query.order_by(
            current.c.callsign.asc().nulls_last(), current.c.identifier
        )
    elif sort == "altitude":
        query = query.order_by(
            current.c.barometric_altitude_m.desc().nulls_last(),
            current.c.identifier,
        )
    elif sort == "speed":
        query = query.order_by(
            current.c.ground_speed_mps.desc().nulls_last(),
            current.c.identifier,
        )
    else:
        query = query.order_by(text("distance_nm"), current.c.identifier)
    rows = list(connection.execute(query.offset(offset).limit(limit + 1)).mappings())
    return [dict(row) for row in rows[:limit]], len(rows) > limit


def traffic_history(
    connection: Session,
    longitude: float,
    latitude: float,
    radius_nm: int,
    *,
    hours: int,
    bucket_seconds: int,
    limit: int,
    now: datetime,
) -> tuple[list[dict], bool]:
    cutoff = now - timedelta(hours=hours)
    bucket = func.date_bin(
        text("make_interval(secs => :bucket_seconds)").bindparams(
            bucket_seconds=bucket_seconds
        ),
        positions.c.observed_at,
        text("TIMESTAMPTZ '2000-01-01 00:00:00+00'"),
    ).label("bucket")
    query = (
        select(
            bucket,
            func.count(positions.c.identifier.distinct()).label("unique_aircraft"),
            func.count().label("observations"),
            func.count()
            .filter(positions.c.on_ground.is_(False))
            .label("airborne_observations"),
            func.count(positions.c.identifier.distinct())
            .filter(positions.c.on_ground.is_(False))
            .label("airborne_aircraft"),
            func.count(positions.c.identifier.distinct())
            .filter(positions.c.on_ground.is_(True))
            .label("ground_aircraft"),
            func.count(positions.c.identifier.distinct())
            .filter(positions.c.on_ground.is_(None))
            .label("ground_unknown_aircraft"),
        )
        .where(
            positions.c.observed_at >= cutoff,
            within_radius(
                positions.c.location,
                longitude,
                latitude,
                radius_nm * NAUTICAL_MILES_TO_METERS,
            ),
        )
        .group_by(bucket)
        .order_by(bucket.desc())
        .limit(limit + 1)
    )
    rows = list(connection.execute(query).mappings())
    return (
        [dict(row) for row in reversed(rows[:limit])],
        len(rows) > limit,
    )


def collection_coverage(connection: Session) -> dict:
    row = (
        connection.execute(
            select(
                func.max(regions.c.last_attempt_at).label("last_attempt_at"),
                func.max(regions.c.last_success_at).label("last_success_at"),
                func.count()
                .filter(regions.c.enabled.is_(True))
                .label("monitored_regions"),
            )
        )
        .mappings()
        .one()
    )
    latest_observation = connection.execute(
        select(func.max(positions.c.observed_at))
    ).scalar_one_or_none()
    return {**row, "latest_observation_at": latest_observation}


def airport_history_coverage(
    connection: Session, longitude: float, latitude: float, radius_nm: int
) -> dict:
    row = (
        connection.execute(
            select(
                func.min(positions.c.observed_at).label("first_observed_at"),
                func.max(positions.c.observed_at).label("last_observed_at"),
                func.count().label("observation_count"),
                func.count(positions.c.identifier.distinct()).label(
                    "distinct_aircraft"
                ),
            ).where(
                within_radius(
                    positions.c.location,
                    longitude,
                    latitude,
                    radius_nm * NAUTICAL_MILES_TO_METERS,
                )
            )
        )
        .mappings()
        .one()
    )
    return dict(row)
