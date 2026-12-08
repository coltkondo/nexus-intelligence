import asyncio
import logging
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Literal

import httpx
from sqlalchemy import Connection, Engine, delete, func, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.collectors.adsb_lol import AdsbLolAdapter, AircraftObservation
from app.collectors.base import CollectionError, Outcome, download_json, source_lock
from app.config import Settings
from app.skyline_config import PROVIDER, RegionConfig
from app.skyline_models import (
    SkylineAircraft,
    SkylineLatest,
    SkylinePosition,
    SkylineProviderState,
    SkylineRegion,
    SkylineRegionSnapshot,
    SkylineRequest,
)

logger = logging.getLogger(__name__)
regions = SkylineRegion.__table__
positions = SkylinePosition.__table__
latest = SkylineLatest.__table__
aircraft = SkylineAircraft.__table__
provider_state = SkylineProviderState.__table__
requests = SkylineRequest.__table__
region_snapshots = SkylineRegionSnapshot.__table__
BUDGET_WINDOW = timedelta(hours=24)
PRUNE_BATCH = 5000
SkylineOutcome = (
    Outcome | Literal["quota_exhausted", "cooldown", "paused", "unknown_region"]
)


def sync_regions(engine: Engine, configured: list[RegionConfig]) -> bool:
    with source_lock(engine, PROVIDER) as connection:
        if connection is None:
            return False
        with connection.begin():
            existing = {row.slug: row for row in connection.execute(select(regions))}
            for region in configured:
                values = region.model_dump()
                previous = existing.get(region.slug)
                if previous is not None and any(
                    getattr(previous, field) != values[field]
                    for field in ("latitude", "longitude", "radius_nm")
                ):
                    # An old snapshot and its counts describe different coverage.
                    connection.execute(
                        delete(latest).where(latest.c.region_slug == region.slug)
                    )
                    connection.execute(
                        delete(region_snapshots).where(
                            region_snapshots.c.region_slug == region.slug
                        )
                    )
                    values.update(
                        last_attempt_at=None,
                        last_success_at=None,
                        source_generated_at=None,
                        last_error=None,
                        consecutive_failures=0,
                        last_invalid_count=None,
                    )
                statement = insert(regions).values(**values, enabled=True)
                connection.execute(
                    statement.on_conflict_do_update(
                        index_elements=[regions.c.slug],
                        set_={
                            field: value
                            for field, value in (values | {"enabled": True}).items()
                            if field != "slug"
                        },
                    )
                )
            connection.execute(
                update(regions)
                .where(regions.c.slug.not_in([region.slug for region in configured]))
                .values(enabled=False)
            )
    return True


def quota_usage(connection: Connection, now: datetime) -> tuple[int, datetime | None]:
    return connection.execute(
        select(func.count(), func.min(requests.c.requested_at)).where(
            requests.c.provider == PROVIDER,
            requests.c.requested_at > now - BUDGET_WINDOW,
        )
    ).one()


def current_time(connection: Connection) -> datetime:
    return connection.execute(select(func.now())).scalar_one()


def cooldown_for(header: str | None, now: datetime) -> datetime:
    if header:
        value = header.strip()
        if value.isascii() and value.isdecimal():
            try:
                return now + timedelta(seconds=max(1, int(value)))
            except OverflowError, ValueError:
                return datetime.max.replace(tzinfo=UTC)
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)
            return max(now + timedelta(seconds=1), retry_at.astimezone(UTC))
        except ValueError, TypeError, OverflowError:
            pass
    return now + timedelta(hours=1)


def reserve_request(
    connection: Connection, slug: str, budget: int, first: bool
) -> None:
    with connection.begin():
        provider = connection.execute(
            select(provider_state)
            .where(provider_state.c.provider == PROVIDER)
            .with_for_update()
        ).one()
        now = connection.execute(select(func.clock_timestamp())).scalar_one()
        if provider.cooldown_until is not None and provider.cooldown_until > now:
            raise CollectionError("cooldown")
        used, _ = quota_usage(connection, now)
        if used >= budget:
            raise CollectionError("quota_exhausted")
        connection.execute(
            insert(requests).values(
                provider=PROVIDER, region_slug=slug, requested_at=now
            )
        )
        if first:
            connection.execute(
                update(regions)
                .where(regions.c.slug == slug)
                .values(last_attempt_at=now)
            )


def record_cooldown(connection: Connection, header: str | None) -> None:
    with connection.begin():
        until = cooldown_for(header, current_time(connection))
        connection.execute(
            update(provider_state)
            .where(provider_state.c.provider == PROVIDER)
            .values(
                cooldown_until=func.greatest(provider_state.c.cooldown_until, until),
            )
        )


def snapshot_counts(records: list[AircraftObservation]) -> dict[str, int]:
    return {
        "total": len(records),
        "airborne": sum(record.on_ground is False for record in records),
        "on_ground": sum(record.on_ground is True for record in records),
        "ground_status_unknown": sum(record.on_ground is None for record in records),
    }


def prune_history(
    connection: Connection,
    now: datetime,
    last_pruned_at: datetime | None,
    retention_days: int,
) -> None:
    if last_pruned_at and last_pruned_at + timedelta(hours=1) > now:
        return
    cutoff = now - timedelta(days=retention_days)
    expired = (
        select(positions.c.identifier, positions.c.observed_at)
        .where(positions.c.observed_at < cutoff)
        .order_by(positions.c.observed_at)
        .limit(PRUNE_BATCH)
    )
    removed = connection.execute(
        delete(positions).where(
            tuple_(positions.c.identifier, positions.c.observed_at).in_(expired)
        )
    ).rowcount
    orphans = (
        select(aircraft.c.identifier)
        .where(
            aircraft.c.last_collected_at < cutoff,
            ~select(positions.c.identifier)
            .where(positions.c.identifier == aircraft.c.identifier)
            .exists(),
        )
        .limit(PRUNE_BATCH)
    )
    removed_aircraft = connection.execute(
        delete(aircraft).where(aircraft.c.identifier.in_(orphans))
    ).rowcount
    old_requests = (
        select(requests.c.id)
        .where(
            requests.c.provider == PROVIDER,
            requests.c.requested_at < now - timedelta(days=7),
        )
        .limit(PRUNE_BATCH)
    )
    removed_requests = connection.execute(
        delete(requests).where(requests.c.id.in_(old_requests))
    ).rowcount
    removed_history = connection.execute(
        delete(region_snapshots).where(region_snapshots.c.collected_at < cutoff)
    ).rowcount
    if max(removed, removed_aircraft, removed_requests, removed_history) < PRUNE_BATCH:
        connection.execute(
            update(provider_state)
            .where(provider_state.c.provider == PROVIDER)
            .values(last_pruned_at=now)
        )


def collect_skyline(
    engine: Engine,
    settings: Settings,
    *,
    region_slug: str | None = None,
    force: bool = False,
    client: httpx.AsyncClient | None = None,
) -> SkylineOutcome:
    with source_lock(engine, PROVIDER) as connection:
        if connection is None:
            return "busy"
        with connection.begin():
            connection.execute(text("SET LOCAL statement_timeout = '5s'"))
            now = current_time(connection)
            provider = connection.execute(
                select(provider_state).where(provider_state.c.provider == PROVIDER)
            ).one()
            prune_history(
                connection,
                now,
                provider.last_pruned_at,
                settings.skyline_retention_days,
            )
            if not settings.skyline_enabled and not force:
                return "paused"
            if provider.cooldown_until is not None and provider.cooldown_until > now:
                return "cooldown"
            query = select(regions).where(regions.c.enabled.is_(True))
            if region_slug is not None:
                query = query.where(regions.c.slug == region_slug)
            region = (
                connection.execute(
                    query.order_by(
                        regions.c.last_attempt_at.asc().nullsfirst(), regions.c.slug
                    ).limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if region is None:
                return "unknown_region" if region_slug else "not_due"
            if (
                not force
                and region.last_attempt_at
                and now - region.last_attempt_at
                < timedelta(seconds=settings.skyline_interval_seconds)
            ):
                return "not_due"

        slug = region.slug
        adapter = AdsbLolAdapter(
            RegionConfig.model_validate(
                {name: region[name] for name in RegionConfig.model_fields}
            ),
            settings.skyline_interval_seconds,
        )
        sent = False

        def reserve() -> None:
            nonlocal sent
            reserve_request(connection, slug, settings.skyline_daily_budget, not sent)
            sent = True

        async def fetch(transport: httpx.AsyncClient) -> object:
            key = settings.skyline_api_key.get_secret_value()
            return await download_json(
                transport,
                adapter.url,
                settings.collector_timeout_seconds,
                settings.collector_max_attempts,
                before_attempt=reserve,
                on_throttled=lambda header: record_cooldown(connection, header),
                headers={"x-api-key": key} if key else None,
            )

        async def download() -> object:
            if client is not None:
                return await fetch(client)
            async with httpx.AsyncClient(
                trust_env=False,
                headers={
                    "User-Agent": "NEXUS-Intelligence/0.1",
                    "Accept": "application/json",
                },
            ) as transport:
                return await fetch(transport)

        try:
            batch = adapter.normalize(asyncio.run(download()))
            with connection.begin():
                connection.execute(text("SET LOCAL statement_timeout = '5s'"))
                now = current_time(connection)
                assert batch.generated_at is not None
                if batch.generated_at > now + timedelta(minutes=2):
                    raise CollectionError("future_snapshot")
                if (
                    region.source_generated_at
                    and batch.generated_at < region.source_generated_at
                ):
                    raise CollectionError("older_snapshot")
                adapter.store(connection, batch.records, now)
                connection.execute(
                    insert(region_snapshots)
                    .values(
                        region_slug=slug,
                        collected_at=now,
                        **snapshot_counts(batch.records),
                    )
                    .on_conflict_do_nothing(
                        index_elements=[
                            region_snapshots.c.region_slug,
                            region_snapshots.c.collected_at,
                        ]
                    )
                )
                connection.execute(
                    update(regions)
                    .where(regions.c.slug == slug)
                    .values(
                        last_success_at=now,
                        source_generated_at=batch.generated_at,
                        last_error=None,
                        consecutive_failures=0,
                        last_invalid_count=batch.invalid_count,
                    )
                )
        except (CollectionError, SQLAlchemyError) as error:
            if connection.invalidated:
                raise
            reason = (
                str(error)
                if isinstance(error, CollectionError)
                else "persistence_error"
            )
            if not sent and reason in {"quota_exhausted", "cooldown"}:
                return "quota_exhausted" if reason == "quota_exhausted" else "cooldown"
            with connection.begin():
                connection.execute(
                    update(regions)
                    .where(regions.c.slug == slug)
                    .values(
                        last_error=reason,
                        consecutive_failures=regions.c.consecutive_failures + 1,
                    )
                )
            logger.warning(
                "collection_failed source=%s region=%s reason=%s",
                PROVIDER,
                slug,
                reason,
            )
            return "failed"

        logger.info(
            "collection_completed source=%s region=%s positions=%d invalid=%d",
            PROVIDER,
            slug,
            len(batch.records),
            batch.invalid_count,
        )
        return "collected"
