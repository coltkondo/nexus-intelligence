"""STORM collection in the shared ingestion worker.

Every provider is scheduled independently and protected by a PostgreSQL
advisory lock, so a restart or a second worker process cannot duplicate a
provider request. Foreground browser reads never reach a provider.
"""

import asyncio
import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import batched
from typing import Literal

import httpx
from sqlalchemy import Connection, Engine, and_, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.collectors.base import CollectionError, Outcome, source_lock
from app.config import Settings
from app.storm.alerts import alert_display_priority
from app.storm.config import StormLocationConfig
from app.storm.http import FetchResult, cache_expiry, fetch, retry_after_seconds
from app.storm.models import (
    NORMALIZATION_VERSION,
    StormAlert,
    StormAlertGeometry,
    StormAlertVersion,
    StormForecastRun,
    StormForecastValue,
    StormLocation,
    StormProviderHealth,
    StormProviderRequest,
    StormRasterFrame,
    StormRasterProduct,
    StormStation,
    StormStationObservation,
    StormZone,
)
from app.storm.providers import nws, open_meteo
from app.storm.providers.base import (
    AlertRecord,
    ForecastSeries,
    ObservationRecord,
    RasterCatalog,
    StationRecord,
    StormDataError,
    ZoneRecord,
)
from app.storm.providers.raster import (
    IEM_CATALOG_URL,
    NOWCOAST_CAPABILITIES_URL,
    iem_catalog,
    nowcoast_catalog,
)

logger = logging.getLogger(__name__)
BUDGET_WINDOW = timedelta(hours=24)
StormOutcome = (
    Outcome
    | Literal[
        "paused",
        "cooldown",
        "budget_exhausted",
        "unknown_location",
        "unavailable",
    ]
)

health = StormProviderHealth.__table__
requests = StormProviderRequest.__table__
stations = StormStation.__table__
observations = StormStationObservation.__table__
locations = StormLocation.__table__
runs = StormForecastRun.__table__
values = StormForecastValue.__table__
alerts = StormAlert.__table__
geometries = StormAlertGeometry.__table__
versions = StormAlertVersion.__table__
zones = StormZone.__table__
raster_products = StormRasterProduct.__table__
raster_frames = StormRasterFrame.__table__

ALERT_UPDATE_FIELDS = (
    "event",
    "headline",
    "description",
    "instruction",
    "area_desc",
    "severity",
    "certainty",
    "urgency",
    "status",
    "message_type",
    "category",
    "response",
    "sender_name",
    "issuing_office",
    "scope",
    "sent_at",
    "effective_at",
    "onset_at",
    "expires_at",
    "ends_at",
    "withdrawn_at",
    "last_seen_at",
    "updated_at",
    "zones",
    "references",
    "source_url",
    "display_priority",
    "content_hash",
    "parameters",
    "source_metadata",
    "normalization_version",
)

RASTER_PRODUCT_UPDATE_FIELDS = (
    "title",
    "description",
    "crs",
    "image_format",
    "temporal_support",
    "attribution",
    "license_name",
    "license_url",
    "homepage",
    "coverage_min_lon",
    "coverage_min_lat",
    "coverage_max_lon",
    "coverage_max_lat",
    "url_template",
    "source_metadata",
    "last_seen_at",
    "enabled",
)


@contextmanager
def _tx(connection: Connection) -> Iterator[None]:
    """Open a write transaction, clearing an implicit read transaction first.

    Collectors read provider state, release the transaction, perform network
    I/O and only then write. Every read autobegins a transaction, so a plain
    ``connection.begin()`` afterwards would raise ``InvalidRequestError``.
    Rolling the read-only transaction back is lossless and keeps each write
    in its own short transaction.
    """
    if connection.in_transaction():
        connection.rollback()
    with connection.begin():
        yield


def _current(connection: Connection) -> datetime:
    return connection.execute(select(func.now())).scalar_one()


def _json(payload: bytes) -> object:
    try:
        return json.loads(payload)
    except (ValueError, RecursionError) as error:
        raise StormDataError("invalid_json") from error


def _ensure_health(
    connection: Connection, provider: str, product: str, scope: str | None = None
) -> None:
    connection.execute(
        insert(health)
        .values(
            provider=provider,
            product=product,
            consecutive_failures=0,
            total_failures=0,
            scope=scope,
        )
        .on_conflict_do_nothing(index_elements=[health.c.provider, health.c.product])
    )


def _health_row(connection: Connection, provider: str, product: str):
    return connection.execute(
        select(health).where(health.c.provider == provider, health.c.product == product)
    ).one()


def _reserve(connection: Connection, provider: str, product: str, budget: int) -> None:
    """Reserve one provider request in the shared rolling 24-hour ledger."""
    with _tx(connection):
        now = _current(connection)
        used = connection.execute(
            select(func.count()).where(
                requests.c.provider == provider,
                requests.c.requested_at > now - BUDGET_WINDOW,
            )
        ).scalar_one()
        if used >= budget:
            raise CollectionError("budget_exhausted")
        connection.execute(
            insert(requests).values(
                provider=provider, product=product, requested_at=now
            )
        )


def _record_success(
    connection: Connection,
    provider: str,
    product: str,
    *,
    count: int | None,
    invalid: int | None,
    headers: dict[str, str] | None = None,
    duration_ms: int | None = None,
    not_modified: bool = False,
    cache_cap: int = 0,
) -> None:
    now = _current(connection)
    payload: dict = {
        "last_success_at": now,
        "last_error": None,
        "consecutive_failures": 0,
        "last_duration_ms": duration_ms,
    }
    if count is not None:
        payload["last_record_count"] = count
    if invalid is not None:
        payload["last_invalid_count"] = invalid
    if not_modified:
        payload["last_not_modified_at"] = now
    if headers is not None:
        etag = headers.get("etag")
        if etag:
            payload["cache_etag"] = etag[:256]
        modified = headers.get("last-modified")
        if modified:
            payload["cache_last_modified"] = modified[:64]
        payload["cache_expires_at"] = (
            cache_expiry(headers, now, max_seconds=cache_cap) if cache_cap else None
        )
    connection.execute(
        update(health)
        .where(health.c.provider == provider, health.c.product == product)
        .values(**payload)
    )


def _record_failure(
    connection: Connection, provider: str, product: str, reason: str
) -> None:
    if connection.invalidated:
        return
    with _tx(connection):
        connection.execute(
            update(health)
            .where(health.c.provider == provider, health.c.product == product)
            .values(
                last_error=reason[:64],
                consecutive_failures=health.c.consecutive_failures + 1,
                total_failures=health.c.total_failures + 1,
            )
        )


def _apply_cooldown(
    connection: Connection, provider: str, product: str, header: str | None
) -> None:
    with _tx(connection):
        now = _current(connection)
        seconds = retry_after_seconds(header, now) or 3600
        until = now + timedelta(seconds=min(max(seconds, 60), 86400))
        connection.execute(
            update(health)
            .where(health.c.provider == provider, health.c.product == product)
            .values(
                cooldown_until=func.greatest(
                    func.coalesce(health.c.cooldown_until, until), until
                )
            )
        )


def _is_due(row, now: datetime, interval: int, *, force: bool) -> bool:
    """A provider is due only when our cadence has elapsed.

    Provider cache headers are stored as ``cache_expires_at`` capped at the
    configured interval, so the cadence and the provider window agree.
    """
    if force:
        return True
    if row.last_attempt_at is None:
        return True
    return now - row.last_attempt_at >= timedelta(seconds=interval)


def prune_storm(connection: Connection, now: datetime, settings: Settings) -> None:
    connection.execute(
        delete(observations).where(
            observations.c.observed_at
            < now - timedelta(days=settings.storm_observation_retention_days)
        )
    )
    connection.execute(
        text(
            """
            DELETE FROM nexus.storm_forecast_runs AS r
            WHERE r.recorded_at < :cutoff
              AND r.id <> (
                SELECT n.id FROM nexus.storm_forecast_runs AS n
                WHERE n.location_id = r.location_id
                  AND n.provider = r.provider
                  AND n.product = r.product
                ORDER BY n.recorded_at DESC, n.id DESC
                LIMIT 1
              )
            """
        ),
        {
            "cutoff": now - timedelta(days=settings.storm_forecast_retention_days),
        },
    )
    connection.execute(
        text(
            """
            DELETE FROM nexus.storm_alerts
            WHERE COALESCE(withdrawn_at, cancelled_at, ends_at, expires_at) < :cutoff
            """
        ),
        {"cutoff": now - timedelta(days=settings.storm_alert_retention_days)},
    )
    connection.execute(
        delete(raster_frames).where(
            raster_frames.c.frame_time
            < now - timedelta(hours=settings.storm_raster_retention_hours)
        )
    )
    connection.execute(
        delete(requests).where(
            requests.c.requested_at
            < now - timedelta(days=settings.storm_provider_log_retention_days)
        )
    )


def _prune_if_due(
    connection: Connection, now: datetime, settings: Settings, last_pruned_at
) -> None:
    if last_pruned_at is not None and last_pruned_at + timedelta(hours=1) > now:
        return
    prune_storm(connection, now, settings)
    connection.execute(
        update(health)
        .where(health.c.last_pruned_at.is_(None) | (health.c.last_pruned_at < now))
        .values(last_pruned_at=now)
    )


def sync_locations(engine: Engine, configured: list[StormLocationConfig]) -> bool:
    with source_lock(engine, "storm:locations") as connection:
        if connection is None:
            return False
        with _tx(connection):
            now = _current(connection)
            existing = {
                row.slug: row
                for row in connection.execute(
                    select(
                        locations.c.slug,
                        locations.c.priority,
                        func.ST_X(locations.c.location).label("longitude"),
                        func.ST_Y(locations.c.location).label("latitude"),
                    )
                )
            }
            for location in configured:
                previous = existing.get(location.slug)
                moved = previous is not None and (
                    abs(float(previous.longitude) - location.longitude) > 1e-9
                    or abs(float(previous.latitude) - location.latitude) > 1e-9
                )
                values = {
                    "slug": location.slug,
                    "name": location.name,
                    "location": func.ST_SetSRID(
                        func.ST_MakePoint(location.longitude, location.latitude), 4326
                    ),
                    "timezone": location.timezone,
                    "enabled": True,
                    "origin": "config",
                    # The insert candidate must always carry a non-null priority,
                    # even though the conflict update keeps the stored value.
                    "priority": (
                        previous.priority if previous is not None else location.priority
                    ),
                    "updated_at": now,
                }
                if moved:
                    values.update(
                        nws_grid_id=None,
                        nws_grid_x=None,
                        nws_grid_y=None,
                        nws_office=None,
                        nws_forecast_url=None,
                        nws_hourly_url=None,
                        nws_observation_stations_url=None,
                        nws_forecast_zone=None,
                        nws_county_zone=None,
                        nws_fire_weather_zone=None,
                        nws_radar_station=None,
                        grid_resolved_at=None,
                        last_attempt_at=None,
                        last_success_at=None,
                        last_error=None,
                        consecutive_failures=0,
                    )
                statement = insert(locations).values(**values, created_at=now)
                update_values = {
                    key: value for key, value in values.items() if key != "slug"
                }
                if previous is None:
                    update_values["created_at"] = now
                connection.execute(
                    statement.on_conflict_do_update(
                        index_elements=[locations.c.slug], set_=update_values
                    )
                )
            connection.execute(
                update(locations)
                .where(
                    locations.c.origin == "config",
                    locations.c.slug.not_in([location.slug for location in configured]),
                )
                .values(enabled=False, updated_at=now)
            )
    return True


def _store_station(
    connection: Connection,
    record: StationRecord,
    now: datetime,
    aviation_icao: set[str],
) -> None:
    values = {
        "provider": record.provider,
        "station_identifier": record.station_identifier,
        "name": record.name[:160],
        "timezone": record.timezone,
        "station_type": record.station_type,
        "location": func.ST_SetSRID(
            func.ST_MakePoint(record.longitude, record.latitude), 4326
        ),
        "elevation_m": record.elevation_m,
        "country": record.country,
        "state": record.state,
        "county": record.county,
        "forecast_zone": record.forecast_zone,
        "county_zone": record.county_zone,
        "fire_weather_zone": record.fire_weather_zone,
        "observation_url": record.observation_url,
        "aviation_icao": (
            record.station_identifier
            if record.station_identifier in aviation_icao
            else None
        ),
        "source_metadata": record.source_metadata,
        "last_seen_at": now,
        "updated_at": now,
        "enabled": True,
    }
    statement = insert(stations).values(**values, first_seen_at=now)
    connection.execute(
        statement.on_conflict_do_update(
            index_elements=[
                stations.c.provider,
                stations.c.station_identifier,
            ],
            set_={
                key: getattr(statement.excluded, key)
                for key in values
                if key not in {"provider", "station_identifier"}
            },
        )
    )


def _station_id(
    connection: Connection,
    provider: str,
    identifier: str,
    record: ObservationRecord,
    now: datetime,
) -> int | None:
    found = connection.execute(
        select(stations.c.id).where(
            stations.c.provider == provider,
            stations.c.station_identifier == identifier,
        )
    ).scalar_one_or_none()
    if found is not None:
        return found
    if record.latitude is None or record.longitude is None:
        return None
    return connection.execute(
        insert(stations)
        .values(
            provider=provider,
            station_identifier=identifier,
            name=identifier,
            timezone=None,
            station_type=None,
            location=func.ST_SetSRID(
                func.ST_MakePoint(record.longitude, record.latitude), 4326
            ),
            elevation_m=None,
            country=None,
            state=None,
            county=None,
            forecast_zone=None,
            county_zone=None,
            fire_weather_zone=None,
            observation_url=nws.observation_url(identifier),
            aviation_icao=None,
            source_metadata={"provisional": True},
            first_seen_at=now,
            last_seen_at=now,
            updated_at=now,
            enabled=True,
        )
        .on_conflict_do_nothing(
            index_elements=[stations.c.provider, stations.c.station_identifier]
        )
        .returning(stations.c.id)
    ).scalar_one_or_none()


def _store_observation(
    connection: Connection, record: ObservationRecord, now: datetime
) -> bool:
    station_id = _station_id(
        connection, record.provider, record.station_identifier, record, now
    )
    if station_id is None:
        return False
    values = {
        "station_id": station_id,
        "provider": record.provider,
        "observed_at": record.observed_at,
        "collected_at": now,
        "text_description": record.text_description,
        "temperature_c": record.temperature_c,
        "dewpoint_c": record.dewpoint_c,
        "relative_humidity_pct": record.relative_humidity_pct,
        "wind_direction_deg": record.wind_direction_deg,
        "wind_speed_kmh": record.wind_speed_kmh,
        "wind_gust_kmh": record.wind_gust_kmh,
        "barometric_pressure_hpa": record.barometric_pressure_hpa,
        "sea_level_pressure_hpa": record.sea_level_pressure_hpa,
        "visibility_m": record.visibility_m,
        "wind_chill_c": record.wind_chill_c,
        "heat_index_c": record.heat_index_c,
        "cloud_layers": record.cloud_layers,
        "source_metadata": record.source_metadata,
        "normalization_version": NORMALIZATION_VERSION,
    }
    statement = insert(observations).values(**values)
    connection.execute(
        statement.on_conflict_do_update(
            index_elements=[
                observations.c.station_id,
                observations.c.observed_at,
            ],
            set_={
                key: getattr(statement.excluded, key)
                for key in values
                if key not in {"station_id", "observed_at"}
            },
        )
    )
    return True


def _alert_values(record: AlertRecord, now: datetime) -> dict:
    return {
        "provider": record.provider,
        "provider_alert_id": record.provider_alert_id,
        "event": record.event,
        "headline": record.headline,
        "description": record.description,
        "instruction": record.instruction,
        "area_desc": record.area_desc,
        "severity": record.severity,
        "certainty": record.certainty,
        "urgency": record.urgency,
        "status": record.status,
        "message_type": record.message_type,
        "category": record.category,
        "response": record.response,
        "sender_name": record.sender_name,
        "issuing_office": record.issuing_office or record.sender_name,
        "scope": record.scope,
        "sent_at": record.sent_at,
        "effective_at": record.effective_at,
        "onset_at": record.onset_at,
        "expires_at": record.expires_at,
        "ends_at": record.ends_at,
        "cancelled_at": now if record.cancelled else None,
        "withdrawn_at": None,
        "first_seen_at": now,
        "last_seen_at": now,
        "updated_at": now,
        "zones": record.zones,
        "references": record.references,
        "source_url": record.source_url,
        "display_priority": alert_display_priority(record),
        "content_hash": record.content_hash(),
        "parameters": record.parameters,
        "source_metadata": record.source_metadata,
        "normalization_version": NORMALIZATION_VERSION,
    }


def _zone_key(ref: dict) -> tuple[str, str] | None:
    zone_type = ref.get("type")
    zone_id = ref.get("id")
    if not isinstance(zone_type, str) or not isinstance(zone_id, str):
        return None
    return zone_type, zone_id


def _required_zone_refs(records: list[AlertRecord]) -> list[dict]:
    refs: dict[tuple[str, str], dict] = {}
    for record in records:
        if record.geometry is not None:
            continue
        for ref in record.zone_refs:
            key = _zone_key(ref)
            if key is not None:
                refs.setdefault(key, ref)
    return list(refs.values())


def _cached_zones(
    connection: Connection, refs: list[dict]
) -> dict[tuple[str, str], ZoneRecord]:
    if not refs:
        return {}
    clauses = [
        and_(
            zones.c.zone_type == ref["type"],
            zones.c.zone_id == ref["id"],
        )
        for ref in refs
        if _zone_key(ref) is not None
    ]
    if not clauses:
        return {}
    rows = connection.execute(
        select(
            zones,
            func.ST_AsGeoJSON(zones.c.geometry).label("geojson"),
        ).where(or_(*clauses))
    ).mappings()
    cached: dict[tuple[str, str], ZoneRecord] = {}
    for row in rows:
        try:
            geometry = json.loads(row["geojson"])
        except TypeError, ValueError:
            continue
        cached[(row["zone_type"], row["zone_id"])] = ZoneRecord(
            provider=row["provider"],
            zone_id=row["zone_id"],
            zone_type=row["zone_type"],
            name=row["name"],
            state=row["state"],
            geometry=geometry,
            source_url=row["source_url"],
            source_metadata=row["source_metadata"],
        )
    return cached


def _fetch_missing_zones(
    settings: Settings,
    connection: Connection,
    refs: list[dict],
    client: httpx.AsyncClient | None,
) -> dict[tuple[str, str], ZoneRecord]:
    """Fetch a bounded set of missing NWS zone boundaries.

    Zone failures never fail the alert collection. The alert remains listed and
    its geometry is labelled partial or unavailable rather than fabricated.
    """
    needed = refs[: settings.storm_zone_fetch_limit]
    if not needed:
        return {}

    async def download_all(transport: httpx.AsyncClient) -> dict:
        found: dict[tuple[str, str], ZoneRecord] = {}
        for ref in needed:
            key = _zone_key(ref)
            if key is None:
                continue
            try:
                result = await fetch(
                    transport,
                    nws.zone_url(ref["type"], ref["id"]),
                    timeout=settings.storm_timeout_seconds,
                    attempts=settings.collector_max_attempts,
                    headers=_provider_headers(settings, "application/geo+json"),
                    before_attempt=lambda: _reserve(
                        connection, "nws", "alerts", settings.storm_nws_daily_budget
                    ),
                )
                found[key] = nws.normalize_zone(
                    _json(result.payload),
                    zone_type=ref["type"],
                    zone_id=ref["id"],
                )
            except CollectionError as error:
                logger.warning(
                    "storm_zone_failed zone=%s:%s reason=%s",
                    ref["type"],
                    ref["id"],
                    error,
                )
                if str(error) == "budget_exhausted":
                    break
        return found

    if client is not None:
        return asyncio.run(download_all(client))

    async def runner() -> dict:
        async with httpx.AsyncClient(trust_env=False) as transport:
            return await download_all(transport)

    return asyncio.run(runner())


def _store_zone_records(
    connection: Connection,
    records: dict[tuple[str, str], ZoneRecord],
    now: datetime,
) -> None:
    if not records:
        return
    with _tx(connection):
        for record in records.values():
            values = {
                "provider": record.provider,
                "zone_id": record.zone_id,
                "zone_type": record.zone_type,
                "name": record.name,
                "state": record.state,
                "geometry": func.ST_Multi(
                    func.ST_SetSRID(
                        func.ST_GeomFromGeoJSON(json.dumps(record.geometry)), 4326
                    )
                ),
                "source_url": record.source_url,
                "source_metadata": record.source_metadata,
                "fetched_at": now,
                "last_seen_at": now,
            }
            statement = insert(zones).values(**values, first_seen_at=now)
            connection.execute(
                statement.on_conflict_do_update(
                    index_elements=[zones.c.provider, zones.c.zone_id],
                    set_={
                        "zone_type": statement.excluded.zone_type,
                        "name": statement.excluded.name,
                        "state": statement.excluded.state,
                        "geometry": statement.excluded.geometry,
                        "source_url": statement.excluded.source_url,
                        "source_metadata": statement.excluded.source_metadata,
                        "fetched_at": statement.excluded.fetched_at,
                        "last_seen_at": statement.excluded.last_seen_at,
                    },
                )
            )


def _resolve_alert_zones(
    connection: Connection,
    records: list[AlertRecord],
    settings: Settings,
    client: httpx.AsyncClient | None,
) -> dict[tuple[str, str], ZoneRecord]:
    refs = _required_zone_refs(records)
    cached = _cached_zones(connection, refs)
    missing = [ref for ref in refs if _zone_key(ref) not in cached]
    fetched = _fetch_missing_zones(settings, connection, missing, client)
    _store_zone_records(connection, fetched, _current(connection))
    return {**cached, **fetched}


def _geometry_plan(
    record: AlertRecord, zone_records: dict[tuple[str, str], ZoneRecord]
) -> tuple[str | None, str, list[str], list[str]]:
    refs = [
        f"{ref['type']}:{ref['id']}"
        for ref in record.zone_refs
        if _zone_key(ref) is not None
    ]
    if record.geometry is not None:
        return "polygon", "direct", refs, []
    resolved = [
        f"{ref['type']}:{ref['id']}"
        for ref in record.zone_refs
        if _zone_key(ref) in zone_records
    ]
    if not resolved:
        return None, "none", refs, []
    quality = "zone_derived" if len(resolved) == len(refs) else "zone_partial"
    return "zone", quality, refs, resolved


def _store_alert_geometry(
    connection: Connection,
    alert_id: int,
    record: AlertRecord,
    plan: tuple[str | None, str, list[str], list[str]],
    zone_records: dict[tuple[str, str], ZoneRecord],
    now: datetime,
) -> None:
    source, quality, zone_ids, resolved_zone_ids = plan
    connection.execute(delete(geometries).where(geometries.c.alert_id == alert_id))
    if source == "polygon" and record.geometry is not None:
        connection.execute(
            text(
                """
                INSERT INTO nexus.storm_alert_geometries
                    (alert_id, source, quality, zone_ids, resolved_zone_ids,
                     geometry, created_at)
                VALUES (
                    :alert_id, 'polygon', 'direct', CAST(:zone_ids AS jsonb),
                    '[]'::jsonb,
                    ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)),
                    :now
                )
                """
            ),
            {
                "alert_id": alert_id,
                "zone_ids": json.dumps(zone_ids),
                "geojson": json.dumps(record.geometry, separators=(",", ":")),
                "now": now,
            },
        )
        return
    if source != "zone" or not resolved_zone_ids:
        return
    parsed = [
        zone_records[key]
        for key in (
            _zone_key(ref)
            for ref in record.zone_refs
            if f"{ref['type']}:{ref['id']}" in resolved_zone_ids
        )
        if key is not None and key in zone_records
    ]
    if not parsed:
        return
    connection.execute(
        text(
            """
            WITH parts AS (
                SELECT ST_SetSRID(ST_GeomFromGeoJSON(value), 4326) AS geom
                FROM json_array_elements_text(CAST(:geometries AS json)) AS value
            )
            INSERT INTO nexus.storm_alert_geometries
                (alert_id, source, quality, zone_ids, resolved_zone_ids,
                 geometry, created_at)
            SELECT :alert_id, 'zone', :quality, CAST(:zone_ids AS jsonb),
                   CAST(:resolved_zone_ids AS jsonb),
                   ST_Multi(ST_Union(geom)), :now
            FROM parts
            """
        ),
        {
            "alert_id": alert_id,
            "quality": quality,
            "zone_ids": json.dumps(zone_ids),
            "resolved_zone_ids": json.dumps(resolved_zone_ids),
            "geometries": json.dumps(
                [zone.geometry for zone in parsed], separators=(",", ":")
            ),
            "now": now,
        },
    )


def _store_alert_version(
    connection: Connection,
    alert_id: int,
    record: AlertRecord,
    quality: str,
    now: datetime,
) -> None:
    connection.execute(
        insert(versions)
        .values(
            alert_id=alert_id,
            content_hash=record.content_hash(),
            event=record.event,
            headline=record.headline,
            severity=record.severity,
            status=record.status,
            message_type=record.message_type,
            sent_at=record.sent_at,
            received_at=now,
            source_url=record.source_url,
            geometry_quality=quality,
            payload=record.snapshot(),
        )
        .on_conflict_do_nothing(
            index_elements=[versions.c.alert_id, versions.c.content_hash]
        )
    )


def _store_alerts(
    connection: Connection,
    records: list[AlertRecord],
    zone_records: dict[tuple[str, str], ZoneRecord],
    *,
    polled_at: datetime,
    scope: str,
    provider: str,
) -> int:
    now = _current(connection)
    stored = 0
    for group in batched(records, 100, strict=False):
        rows = [_alert_values(record, now) for record in list(group)]
        statement = insert(alerts).values(rows)
        statement = statement.on_conflict_do_update(
            index_elements=[alerts.c.provider, alerts.c.provider_alert_id],
            set_={
                **{
                    key: getattr(statement.excluded, key) for key in ALERT_UPDATE_FIELDS
                },
                "cancelled_at": func.coalesce(
                    alerts.c.cancelled_at, statement.excluded.cancelled_at
                ),
            },
        ).returning(alerts.c.id, alerts.c.provider_alert_id)
        identifiers = {
            row.provider_alert_id: row.id for row in connection.execute(statement)
        }
        stored += len(identifiers)
        for alert_record in list(group):
            alert_id = identifiers.get(alert_record.provider_alert_id)
            if alert_id is None:
                continue
            plan = _geometry_plan(alert_record, zone_records)
            _store_alert_geometry(
                connection, alert_id, alert_record, plan, zone_records, now
            )
            _store_alert_version(connection, alert_id, alert_record, plan[1], now)
    connection.execute(
        update(alerts)
        .where(
            alerts.c.provider == provider,
            alerts.c.scope == scope,
            alerts.c.last_seen_at < polled_at,
            alerts.c.withdrawn_at.is_(None),
            alerts.c.cancelled_at.is_(None),
        )
        .values(withdrawn_at=now, updated_at=now)
    )
    return stored


def _bounded(series: ForecastSeries, settings: Settings) -> ForecastSeries:
    limit = (
        settings.storm_forecast_hours
        if series.product == "hourly"
        else settings.storm_forecast_days
    )
    if len(series.points) <= limit:
        return series
    return replace(series, points=series.points[:limit])


def _confirm_latest(
    connection: Connection,
    location_id: int,
    provider: str,
    product: str,
    now: datetime,
) -> None:
    """Mark the newest stored issuance as confirmed by a 304 response."""
    latest_id = connection.execute(
        select(runs.c.id)
        .where(
            runs.c.location_id == location_id,
            runs.c.provider == provider,
            runs.c.product == product,
        )
        .order_by(runs.c.recorded_at.desc(), runs.c.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if latest_id is not None:
        connection.execute(
            update(runs).where(runs.c.id == latest_id).values(last_confirmed_at=now)
        )


def _store_series(
    connection: Connection,
    location_id: int,
    series: ForecastSeries,
    now: datetime,
) -> tuple[bool, int]:
    digest = series.content_hash()
    latest = (
        connection.execute(
            select(runs.c.id, runs.c.content_hash)
            .where(
                runs.c.location_id == location_id,
                runs.c.provider == series.provider,
                runs.c.product == series.product,
            )
            .order_by(runs.c.recorded_at.desc(), runs.c.id.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    if latest is not None and latest["content_hash"] == digest:
        connection.execute(
            update(runs)
            .where(runs.c.id == latest["id"])
            .values(
                last_confirmed_at=now,
                source_metadata=series.source_metadata,
            )
        )
        return False, 0
    run_id = connection.execute(
        insert(runs)
        .values(
            location_id=location_id,
            provider=series.provider,
            product=series.product,
            model=series.model,
            issued_at=series.issued_at,
            recorded_at=now,
            last_confirmed_at=now,
            valid_from=series.valid_from,
            valid_to=series.valid_to,
            content_hash=digest,
            source_metadata=series.source_metadata,
            normalization_version=NORMALIZATION_VERSION,
        )
        .returning(runs.c.id)
    ).scalar_one()
    rows = [{**point.storage_values(), "run_id": run_id} for point in series.points]
    for group in batched(rows, 500, strict=False):
        connection.execute(insert(values).values(list(group)))
    return True, len(rows)


def _store_raster(
    connection: Connection,
    catalog: RasterCatalog,
    provider: str,
    now: datetime,
) -> tuple[int, int]:
    for product in catalog.products:
        product_values = {
            "provider": product.provider,
            "product": product.product,
            "title": product.title,
            "description": product.description,
            "crs": product.crs,
            "image_format": product.image_format,
            "temporal_support": product.temporal_support,
            "attribution": product.attribution,
            "license_name": product.license_name,
            "license_url": product.license_url,
            "homepage": product.homepage,
            "coverage_min_lon": product.coverage_min_lon,
            "coverage_min_lat": product.coverage_min_lat,
            "coverage_max_lon": product.coverage_max_lon,
            "coverage_max_lat": product.coverage_max_lat,
            "url_template": product.url_template,
            "source_metadata": product.source_metadata,
            "last_seen_at": now,
            "enabled": True,
        }
        statement = insert(raster_products).values(**product_values, first_seen_at=now)
        connection.execute(
            statement.on_conflict_do_update(
                index_elements=[
                    raster_products.c.provider,
                    raster_products.c.product,
                ],
                set_={
                    key: getattr(statement.excluded, key)
                    for key in RASTER_PRODUCT_UPDATE_FIELDS
                },
            )
        )
    advertised = [
        product.product for product in catalog.products if product.provider == provider
    ]
    if advertised:
        connection.execute(
            update(raster_products)
            .where(
                raster_products.c.provider == provider,
                raster_products.c.product.not_in(advertised),
            )
            .values(enabled=False)
        )
    stored = 0
    for frame in catalog.frames:
        statement = insert(raster_frames).values(
            provider=frame.provider,
            product=frame.product,
            frame_time=frame.frame_time,
            frame_time_source=frame.frame_time_source,
            crs=frame.crs,
            image_format=frame.image_format,
            url=frame.url,
            coverage_min_lon=frame.coverage_min_lon,
            coverage_min_lat=frame.coverage_min_lat,
            coverage_max_lon=frame.coverage_max_lon,
            coverage_max_lat=frame.coverage_max_lat,
            attribution=frame.attribution,
            retrieved_at=now,
            first_seen_at=now,
            last_seen_at=now,
            source_metadata=frame.source_metadata,
        )
        connection.execute(
            statement.on_conflict_do_update(
                index_elements=[
                    raster_frames.c.provider,
                    raster_frames.c.product,
                    raster_frames.c.frame_time,
                ],
                set_={
                    "last_seen_at": statement.excluded.last_seen_at,
                    "retrieved_at": statement.excluded.retrieved_at,
                    "url": statement.excluded.url,
                    "source_metadata": statement.excluded.source_metadata,
                },
            )
        )
        stored += 1
    return len(catalog.products), stored


def _run(factory, client: httpx.AsyncClient | None) -> FetchResult:
    if client is not None:
        return asyncio.run(factory(client))

    async def runner() -> FetchResult:
        async with httpx.AsyncClient(trust_env=False) as transport:
            return await factory(transport)

    return asyncio.run(runner())


def _provider_headers(settings: Settings, accept: str) -> dict[str, str]:
    return {
        "User-Agent": settings.storm_user_agent,
        "Accept": accept,
        "Accept-Language": "en-US",
    }


def _failure_reason(error: Exception) -> str:
    if isinstance(error, CollectionError):
        return str(error) or "collection_error"
    return "persistence_error"


def collect_alerts(
    engine: Engine,
    settings: Settings,
    *,
    force: bool = False,
    client: httpx.AsyncClient | None = None,
) -> StormOutcome:
    provider, product = nws.PROVIDER, "alerts"
    scope = ",".join(settings.storm_alert_areas)
    with source_lock(engine, f"storm:{provider}:{product}") as connection:
        if connection is None:
            return "busy"
        with _tx(connection):
            _ensure_health(connection, provider, product, scope)
            now = _current(connection)
            state = _health_row(connection, provider, product)
            _prune_if_due(connection, now, settings, state.last_pruned_at)
            if not (settings.storm_enabled and settings.storm_nws_enabled):
                if not force:
                    return "paused"
            if state.cooldown_until is not None and state.cooldown_until > now:
                return "cooldown"
            if not _is_due(
                state, now, settings.storm_alert_interval_seconds, force=force
            ):
                return "not_due"
            connection.execute(
                update(health)
                .where(health.c.provider == provider, health.c.product == product)
                .values(last_attempt_at=now, scope=scope)
            )
        polled_at = now

        def reserve() -> None:
            _reserve(connection, provider, product, settings.storm_nws_daily_budget)

        async def download(transport: httpx.AsyncClient) -> FetchResult:
            return await fetch(
                transport,
                nws.alerts_url(settings.storm_alert_areas),
                timeout=settings.storm_timeout_seconds,
                attempts=settings.collector_max_attempts,
                headers=_provider_headers(settings, "application/geo+json"),
                etag=state.cache_etag,
                last_modified=state.cache_last_modified,
                before_attempt=reserve,
                on_throttled=lambda header: _apply_cooldown(
                    connection, provider, product, header
                ),
            )

        try:
            result = _run(download, client)
            if result.not_modified:
                with _tx(connection):
                    _record_success(
                        connection,
                        provider,
                        product,
                        count=None,
                        invalid=None,
                        headers=result.headers,
                        duration_ms=result.duration_ms,
                        not_modified=True,
                        cache_cap=settings.storm_alert_interval_seconds,
                    )
                return "collected"
            batch = nws.normalize_alerts(_json(result.payload), scope)
            zone_records = _resolve_alert_zones(
                connection, batch.records, settings, client
            )
            with _tx(connection):
                connection.execute(text("SET LOCAL statement_timeout = '15s'"))
                stored = _store_alerts(
                    connection,
                    batch.records,
                    zone_records,
                    polled_at=polled_at,
                    scope=scope,
                    provider=provider,
                )
                _record_success(
                    connection,
                    provider,
                    product,
                    count=stored,
                    invalid=batch.invalid_count,
                    headers=result.headers,
                    duration_ms=result.duration_ms,
                    cache_cap=settings.storm_alert_interval_seconds,
                )
        except (CollectionError, SQLAlchemyError) as error:
            if connection.invalidated:
                raise
            reason = _failure_reason(error)
            if reason == "budget_exhausted":
                return "budget_exhausted"
            _record_failure(connection, provider, product, reason)
            logger.warning(
                "storm_collection_failed provider=%s product=%s reason=%s",
                provider,
                product,
                reason,
            )
            return "failed"
    logger.info(
        "storm_collection_completed provider=%s product=%s records=%d invalid=%d "
        "ignored=%d",
        provider,
        product,
        stored,
        batch.invalid_count,
        batch.ignored_count,
    )
    return "collected"


def collect_station_metadata(
    engine: Engine,
    settings: Settings,
    *,
    force: bool = False,
    client: httpx.AsyncClient | None = None,
) -> StormOutcome:
    provider, product = nws.PROVIDER, "station-metadata"
    with source_lock(engine, f"storm:{provider}:{product}") as connection:
        if connection is None:
            return "busy"
        with _tx(connection):
            _ensure_health(connection, provider, product)
            now = _current(connection)
            state = _health_row(connection, provider, product)
            _prune_if_due(connection, now, settings, state.last_pruned_at)
            if not (settings.storm_enabled and settings.storm_nws_enabled):
                if not force:
                    return "paused"
            if state.cooldown_until is not None and state.cooldown_until > now:
                return "cooldown"
            if not _is_due(
                state,
                now,
                settings.storm_station_metadata_interval_seconds,
                force=force,
            ):
                return "not_due"
            connection.execute(
                update(health)
                .where(health.c.provider == provider, health.c.product == product)
                .values(last_attempt_at=now)
            )
        sent = 0

        def reserve() -> None:
            nonlocal sent
            _reserve(connection, provider, product, settings.storm_nws_daily_budget)
            sent += 1

        async def download(transport: httpx.AsyncClient) -> list[tuple[str, bytes]]:
            results: list[tuple[str, bytes]] = []
            for identifier in settings.storm_stations:
                try:
                    response = await fetch(
                        transport,
                        nws.station_url(identifier),
                        timeout=settings.storm_timeout_seconds,
                        attempts=settings.collector_max_attempts,
                        headers=_provider_headers(settings, "application/geo+json"),
                        before_attempt=reserve,
                        on_throttled=lambda header: _apply_cooldown(
                            connection, provider, product, header
                        ),
                    )
                except CollectionError as error:
                    if str(error) in {"budget_exhausted", "cooldown"}:
                        raise
                    logger.warning(
                        "storm_station_failed station=%s reason=%s",
                        identifier,
                        error,
                    )
                    continue
                results.append((identifier, response.payload))
            if not results:
                raise StormDataError("all_stations_failed")
            return results

        try:
            payloads = _run(download, client)
            known_airports = set(settings.airports)
            stored = 0
            invalid = 0
            with _tx(connection):
                connection.execute(text("SET LOCAL statement_timeout = '15s'"))
                for _identifier, payload in payloads:
                    try:
                        record = nws.normalize_station(_json(payload))
                    except StormDataError:
                        invalid += 1
                        continue
                    _store_station(
                        connection, record, _current(connection), known_airports
                    )
                    stored += 1
                invalid += len(settings.storm_stations) - len(payloads)
                _record_success(
                    connection,
                    provider,
                    product,
                    count=stored,
                    invalid=invalid,
                    cache_cap=settings.storm_station_metadata_interval_seconds,
                )
        except (CollectionError, SQLAlchemyError) as error:
            if connection.invalidated:
                raise
            reason = _failure_reason(error)
            if reason == "budget_exhausted":
                return "budget_exhausted"
            _record_failure(connection, provider, product, reason)
            logger.warning(
                "storm_collection_failed provider=%s product=%s reason=%s",
                provider,
                product,
                reason,
            )
            return "failed"
    logger.info(
        "storm_collection_completed provider=%s product=%s stations=%d invalid=%d",
        provider,
        product,
        stored,
        invalid,
    )
    return "collected"


def collect_observations(
    engine: Engine,
    settings: Settings,
    *,
    force: bool = False,
    client: httpx.AsyncClient | None = None,
) -> StormOutcome:
    provider, product = nws.PROVIDER, "station-observations"
    with source_lock(engine, f"storm:{provider}:{product}") as connection:
        if connection is None:
            return "busy"
        with _tx(connection):
            _ensure_health(connection, provider, product)
            now = _current(connection)
            state = _health_row(connection, provider, product)
            _prune_if_due(connection, now, settings, state.last_pruned_at)
            if not (settings.storm_enabled and settings.storm_nws_enabled):
                if not force:
                    return "paused"
            if state.cooldown_until is not None and state.cooldown_until > now:
                return "cooldown"
            if not _is_due(
                state, now, settings.storm_observation_interval_seconds, force=force
            ):
                return "not_due"
            connection.execute(
                update(health)
                .where(health.c.provider == provider, health.c.product == product)
                .values(last_attempt_at=now)
            )

        def reserve() -> None:
            _reserve(connection, provider, product, settings.storm_nws_daily_budget)

        async def download(transport: httpx.AsyncClient) -> list[tuple[str, bytes]]:
            results: list[tuple[str, bytes]] = []
            for identifier in settings.storm_stations:
                try:
                    response = await fetch(
                        transport,
                        nws.observation_url(identifier),
                        timeout=settings.storm_timeout_seconds,
                        attempts=settings.collector_max_attempts,
                        headers=_provider_headers(settings, "application/geo+json"),
                        before_attempt=reserve,
                        on_throttled=lambda header: _apply_cooldown(
                            connection, provider, product, header
                        ),
                    )
                except CollectionError as error:
                    if str(error) in {"budget_exhausted", "cooldown"}:
                        raise
                    logger.warning(
                        "storm_observation_failed station=%s reason=%s",
                        identifier,
                        error,
                    )
                    continue
                results.append((identifier, response.payload))
            if not results:
                raise StormDataError("all_stations_failed")
            return results

        try:
            payloads = _run(download, client)
            stored = 0
            invalid = len(settings.storm_stations) - len(payloads)
            with _tx(connection):
                connection.execute(text("SET LOCAL statement_timeout = '15s'"))
                now = _current(connection)
                for identifier, payload in payloads:
                    try:
                        record = nws.normalize_observation(_json(payload), identifier)
                    except StormDataError:
                        invalid += 1
                        continue
                    if _store_observation(connection, record, now):
                        stored += 1
                    else:
                        invalid += 1
                _record_success(
                    connection,
                    provider,
                    product,
                    count=stored,
                    invalid=invalid,
                    cache_cap=settings.storm_observation_interval_seconds,
                )
        except (CollectionError, SQLAlchemyError) as error:
            if connection.invalidated:
                raise
            reason = _failure_reason(error)
            if reason == "budget_exhausted":
                return "budget_exhausted"
            _record_failure(connection, provider, product, reason)
            logger.warning(
                "storm_collection_failed provider=%s product=%s reason=%s",
                provider,
                product,
                reason,
            )
            return "failed"
    logger.info(
        "storm_collection_completed provider=%s product=%s observations=%d invalid=%d",
        provider,
        product,
        stored,
        invalid,
    )
    return "collected"


def _collect_nws_forecast(
    connection: Connection,
    settings: Settings,
    location,
    client: httpx.AsyncClient | None,
) -> None:
    provider = nws.PROVIDER
    grid_resolved_at = location["grid_resolved_at"]
    now = _current(connection)
    grid = None
    if (
        grid_resolved_at is None
        or location["nws_hourly_url"] is None
        or now - grid_resolved_at > timedelta(days=settings.storm_grid_refresh_days)
    ):
        _ensure_health(connection, provider, "grid")
        state = _health_row(connection, provider, "grid")
        if state.cooldown_until is not None and state.cooldown_until > now:
            raise CollectionError("cooldown")

        def reserve() -> None:
            _reserve(connection, provider, "grid", settings.storm_nws_daily_budget)

        async def download_grid(transport: httpx.AsyncClient) -> FetchResult:
            return await fetch(
                transport,
                nws.points_url(location["latitude"], location["longitude"]),
                timeout=settings.storm_timeout_seconds,
                attempts=settings.collector_max_attempts,
                headers=_provider_headers(settings, "application/geo+json"),
                before_attempt=reserve,
                on_throttled=lambda header: _apply_cooldown(
                    connection, provider, "grid", header
                ),
            )

        try:
            result = _run(download_grid, client)
            grid = nws.normalize_points(_json(result.payload))
            with _tx(connection):
                connection.execute(
                    update(locations)
                    .where(locations.c.slug == location["slug"])
                    .values(
                        nws_grid_id=grid.grid_id,
                        nws_grid_x=grid.grid_x,
                        nws_grid_y=grid.grid_y,
                        nws_office=grid.office,
                        nws_forecast_url=grid.forecast_url,
                        nws_hourly_url=grid.forecast_hourly_url,
                        nws_observation_stations_url=grid.observation_stations_url,
                        nws_forecast_zone=grid.forecast_zone,
                        nws_county_zone=grid.county_zone,
                        nws_fire_weather_zone=grid.fire_weather_zone,
                        nws_radar_station=grid.radar_station,
                        grid_resolved_at=now,
                        updated_at=now,
                    )
                )
                _record_success(
                    connection,
                    provider,
                    "grid",
                    count=1,
                    invalid=0,
                    headers=result.headers,
                    duration_ms=result.duration_ms,
                    cache_cap=settings.storm_grid_refresh_days * 86400,
                )
        except (CollectionError, SQLAlchemyError) as error:
            reason = _failure_reason(error)
            _record_failure(connection, provider, "grid", reason)
            raise CollectionError(reason) from error

    hourly_url = grid.forecast_hourly_url if grid else location["nws_hourly_url"]
    daily_url = grid.forecast_url if grid else location["nws_forecast_url"]
    model = (
        f"NWS grid {grid.grid_id} {grid.grid_x},{grid.grid_y}"
        if grid
        else location["nws_grid_id"]
    )
    for product, url in (
        ("forecast-hourly", hourly_url),
        ("forecast-daily", daily_url),
    ):
        if url is None:
            raise CollectionError("missing_grid_url")
        _ensure_health(connection, provider, product)
        state = _health_row(connection, provider, product)

        def reserve(product: str = product) -> None:
            _reserve(connection, provider, product, settings.storm_nws_daily_budget)

        def throttled(header: str | None, product: str = product) -> None:
            _apply_cooldown(connection, provider, product, header)

        async def download(
            transport: httpx.AsyncClient,
            url: str = url,
            state=state,
            product: str = product,
        ) -> FetchResult:
            return await fetch(
                transport,
                url,
                timeout=settings.storm_timeout_seconds,
                attempts=settings.collector_max_attempts,
                headers=_provider_headers(settings, "application/geo+json"),
                etag=state.cache_etag,
                last_modified=state.cache_last_modified,
                before_attempt=reserve,
                on_throttled=throttled,
            )

        try:
            result = _run(download, client)
            if result.not_modified:
                with _tx(connection):
                    _record_success(
                        connection,
                        provider,
                        product,
                        count=None,
                        invalid=None,
                        headers=result.headers,
                        duration_ms=result.duration_ms,
                        not_modified=True,
                        cache_cap=settings.storm_forecast_interval_seconds,
                    )
                    _confirm_latest(
                        connection,
                        location["id"],
                        provider,
                        "hourly" if product == "forecast-hourly" else "daily",
                        now,
                    )
                continue
            batch = nws.normalize_forecast(
                _json(result.payload),
                product="hourly" if product == "forecast-hourly" else "daily",
                model=model or "nws",
            )
            series = _bounded(batch.series, settings)
            with _tx(connection):
                connection.execute(text("SET LOCAL statement_timeout = '15s'"))
                _store_series(connection, location["id"], series, _current(connection))
                _record_success(
                    connection,
                    provider,
                    product,
                    count=len(series.points),
                    invalid=batch.invalid_count,
                    headers=result.headers,
                    duration_ms=result.duration_ms,
                    cache_cap=settings.storm_forecast_interval_seconds,
                )
        except (CollectionError, SQLAlchemyError) as error:
            reason = _failure_reason(error)
            _record_failure(connection, provider, product, reason)
            raise CollectionError(reason) from error


def _collect_open_meteo_forecast(
    connection: Connection,
    settings: Settings,
    location,
    client: httpx.AsyncClient | None,
) -> None:
    provider = open_meteo.PROVIDER
    for product in ("forecast-hourly", "forecast-daily"):
        _ensure_health(connection, provider, product)
    state = _health_row(connection, provider, "forecast-hourly")
    now = _current(connection)
    if state.cooldown_until is not None and state.cooldown_until > now:
        raise CollectionError("cooldown")

    def reserve() -> None:
        _reserve(
            connection, provider, "forecast", settings.storm_open_meteo_daily_budget
        )

    async def download(transport: httpx.AsyncClient) -> FetchResult:
        return await fetch(
            transport,
            open_meteo.build_url(
                location["latitude"],
                location["longitude"],
                model=settings.storm_open_meteo_model,
                forecast_days=settings.storm_forecast_days,
                timezone=location["timezone"],
            ),
            timeout=settings.storm_timeout_seconds,
            attempts=settings.collector_max_attempts,
            headers=_provider_headers(settings, "application/json"),
            etag=state.cache_etag,
            last_modified=state.cache_last_modified,
            before_attempt=reserve,
            on_throttled=lambda header: _apply_cooldown(
                connection, provider, "forecast-hourly", header
            ),
        )

    try:
        result = _run(download, client)
        if result.not_modified:
            with _tx(connection):
                for product in ("forecast-hourly", "forecast-daily"):
                    _record_success(
                        connection,
                        provider,
                        product,
                        count=None,
                        invalid=None,
                        headers=result.headers,
                        duration_ms=result.duration_ms,
                        not_modified=True,
                        cache_cap=settings.storm_forecast_interval_seconds,
                    )
                    _confirm_latest(
                        connection,
                        location["id"],
                        provider,
                        "hourly" if product == "forecast-hourly" else "daily",
                        now,
                    )
            return
        batch = open_meteo.normalize(
            _json(result.payload), requested_model=settings.storm_open_meteo_model
        )
        hourly = _bounded(batch.hourly, settings)
        daily = _bounded(batch.daily, settings)
        with _tx(connection):
            connection.execute(text("SET LOCAL statement_timeout = '15s'"))
            stamp = _current(connection)
            _store_series(connection, location["id"], hourly, stamp)
            _store_series(connection, location["id"], daily, stamp)
            _record_success(
                connection,
                provider,
                "forecast-hourly",
                count=len(hourly.points),
                invalid=batch.invalid_count,
                headers=result.headers,
                duration_ms=result.duration_ms,
                cache_cap=settings.storm_forecast_interval_seconds,
            )
            _record_success(
                connection,
                provider,
                "forecast-daily",
                count=len(daily.points),
                invalid=batch.invalid_count,
                headers=result.headers,
                duration_ms=result.duration_ms,
                cache_cap=settings.storm_forecast_interval_seconds,
            )
    except (CollectionError, SQLAlchemyError) as error:
        reason = _failure_reason(error)
        for product in ("forecast-hourly", "forecast-daily"):
            _record_failure(connection, provider, product, reason)
        raise CollectionError(reason) from error


def collect_forecasts(
    engine: Engine,
    settings: Settings,
    *,
    force: bool = False,
    location_slug: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> StormOutcome:
    with source_lock(engine, "storm:forecasts") as connection:
        if connection is None:
            return "busy"
        with _tx(connection):
            for provider in (nws.PROVIDER, open_meteo.PROVIDER):
                for product in ("forecast-hourly", "forecast-daily"):
                    _ensure_health(connection, provider, product)
            now = _current(connection)
            state = _health_row(connection, nws.PROVIDER, "forecast-hourly")
            _prune_if_due(connection, now, settings, state.last_pruned_at)
            if not settings.storm_enabled:
                if not force:
                    return "paused"
            query = select(
                locations,
                func.ST_X(locations.c.location).label("longitude"),
                func.ST_Y(locations.c.location).label("latitude"),
            ).where(locations.c.enabled.is_(True))
            if location_slug is not None:
                query = query.where(locations.c.slug == location_slug)
            rows = [
                row
                for row in connection.execute(
                    query.order_by(
                        locations.c.last_attempt_at.asc().nullsfirst(),
                        locations.c.priority,
                        locations.c.slug,
                    )
                ).mappings()
            ]
            if not rows:
                return "unknown_location" if location_slug else "not_due"
            chosen = None
            for row in rows:
                if force or _is_due(
                    row, now, settings.storm_forecast_interval_seconds, force=force
                ):
                    chosen = row
                    break
            if chosen is None:
                return "not_due"
            connection.execute(
                update(locations)
                .where(locations.c.id == chosen["id"])
                .values(last_attempt_at=now)
            )

        errors: list[str] = []
        successes = 0
        if settings.storm_nws_enabled:
            try:
                _collect_nws_forecast(connection, settings, chosen, client)
                successes += 1
            except (CollectionError, SQLAlchemyError) as error:
                errors.append(f"nws:{_failure_reason(error)}")
                logger.warning(
                    "storm_forecast_failed provider=nws location=%s reason=%s",
                    chosen["slug"],
                    _failure_reason(error),
                )
        if settings.storm_open_meteo_enabled:
            try:
                _collect_open_meteo_forecast(connection, settings, chosen, client)
                successes += 1
            except (CollectionError, SQLAlchemyError) as error:
                errors.append(f"open-meteo:{_failure_reason(error)}")
                logger.warning(
                    "storm_forecast_failed provider=open-meteo location=%s reason=%s",
                    chosen["slug"],
                    _failure_reason(error),
                )
        with _tx(connection):
            if successes:
                connection.execute(
                    update(locations)
                    .where(locations.c.id == chosen["id"])
                    .values(
                        last_success_at=now,
                        consecutive_failures=0,
                        last_error=";".join(errors)[:64] if errors else None,
                    )
                )
            else:
                connection.execute(
                    update(locations)
                    .where(locations.c.id == chosen["id"])
                    .values(
                        consecutive_failures=locations.c.consecutive_failures + 1,
                        last_error=";".join(errors)[:64] or "forecast_failed",
                    )
                )
    logger.info(
        "storm_forecast_collected location=%s providers_ok=%d errors=%s",
        chosen["slug"],
        successes,
        ",".join(errors) or "none",
    )
    return "collected" if successes else "failed"


def collect_nowcoast_raster(
    engine: Engine,
    settings: Settings,
    *,
    force: bool = False,
    client: httpx.AsyncClient | None = None,
) -> StormOutcome:
    return _collect_raster(
        engine,
        settings,
        provider="nowcoast",
        product="radar-catalog",
        url=NOWCOAST_CAPABILITIES_URL,
        accept="text/xml",
        parse=lambda payload, now: nowcoast_catalog(
            payload, frame_limit=settings.storm_raster_frame_limit
        ),
        force=force,
        client=client,
    )


def collect_iem_raster(
    engine: Engine,
    settings: Settings,
    *,
    force: bool = False,
    client: httpx.AsyncClient | None = None,
) -> StormOutcome:
    return _collect_raster(
        engine,
        settings,
        provider="iem",
        product="radar-catalog",
        url=IEM_CATALOG_URL,
        accept="application/json",
        parse=lambda payload, now: iem_catalog(payload, retrieved_at=now),
        force=force,
        client=client,
    )


def _collect_raster(
    engine: Engine,
    settings: Settings,
    *,
    provider: str,
    product: str,
    url: str,
    accept: str,
    parse,
    force: bool,
    client: httpx.AsyncClient | None,
) -> StormOutcome:
    budget = settings.storm_raster_daily_budget
    with source_lock(engine, f"storm:{provider}:{product}") as connection:
        if connection is None:
            return "busy"
        with _tx(connection):
            _ensure_health(connection, provider, product)
            now = _current(connection)
            state = _health_row(connection, provider, product)
            _prune_if_due(connection, now, settings, state.last_pruned_at)
            if not (settings.storm_enabled and settings.storm_raster_enabled):
                if not force:
                    return "paused"
            if state.cooldown_until is not None and state.cooldown_until > now:
                return "cooldown"
            if not _is_due(
                state, now, settings.storm_raster_interval_seconds, force=force
            ):
                return "not_due"
            connection.execute(
                update(health)
                .where(health.c.provider == provider, health.c.product == product)
                .values(last_attempt_at=now)
            )

        def reserve() -> None:
            _reserve(connection, provider, product, budget)

        async def download(transport: httpx.AsyncClient) -> FetchResult:
            return await fetch(
                transport,
                url,
                timeout=settings.storm_timeout_seconds,
                attempts=settings.collector_max_attempts,
                headers=_provider_headers(settings, accept),
                etag=state.cache_etag,
                last_modified=state.cache_last_modified,
                before_attempt=reserve,
                on_throttled=lambda header: _apply_cooldown(
                    connection, provider, product, header
                ),
            )

        try:
            result = _run(download, client)
            if result.not_modified:
                with _tx(connection):
                    _record_success(
                        connection,
                        provider,
                        product,
                        count=None,
                        invalid=None,
                        headers=result.headers,
                        duration_ms=result.duration_ms,
                        not_modified=True,
                        cache_cap=settings.storm_raster_interval_seconds,
                    )
                return "collected"
            catalog = parse(result.payload, _current(connection))
            with _tx(connection):
                connection.execute(text("SET LOCAL statement_timeout = '15s'"))
                products, frames = _store_raster(
                    connection, catalog, provider, _current(connection)
                )
                _record_success(
                    connection,
                    provider,
                    product,
                    count=products,
                    invalid=catalog.invalid_count,
                    headers=result.headers,
                    duration_ms=result.duration_ms,
                    cache_cap=settings.storm_raster_interval_seconds,
                )
        except (CollectionError, SQLAlchemyError) as error:
            if connection.invalidated:
                raise
            reason = _failure_reason(error)
            if reason == "budget_exhausted":
                return "budget_exhausted"
            _record_failure(connection, provider, product, reason)
            logger.warning(
                "storm_collection_failed provider=%s product=%s reason=%s",
                provider,
                product,
                reason,
            )
            return "failed"
    logger.info(
        "storm_collection_completed provider=%s product=%s products=%d frames=%d",
        provider,
        product,
        products,
        frames,
    )
    return "collected"
