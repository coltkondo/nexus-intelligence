"""Aviation Weather Center collector for METAR and TAF products."""

import asyncio
import json
import logging
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from itertools import batched
from typing import Literal

import httpx
from sqlalchemy import Connection, Engine, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.aviation.models import (
    Airport,
    AviationTaf,
    AviationWeatherObservation,
    AviationWeatherRequest,
    AviationWeatherState,
)
from app.aviation.weather import (
    NORMALIZATION_VERSION,
    TafRecord,
    WeatherDataError,
    WeatherRecord,
    normalize_metar,
    normalize_taf,
)
from app.collectors.base import CollectionError, Outcome, source_lock
from app.config import Settings

logger = logging.getLogger(__name__)
PROVIDER = "aviationweather.gov"
ORIGIN = "https://aviationweather.gov"
METAR_PATH = "/api/data/metar"
TAF_PATH = "/api/data/taf"
USER_AGENT = "NEXUS-Intelligence/0.1 (self-hosted airport intelligence)"
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 5000
PRUNE_BATCH = 5000
BUDGET_WINDOW = timedelta(hours=24)
Product = Literal["metar", "taf"]
WeatherOutcome = (
    Outcome
    | Literal[
        "paused",
        "cooldown",
        "rate_limited",
        "budget_exhausted",
        "no_airports",
        "unknown_product",
    ]
)
states = AviationWeatherState.__table__
requests = AviationWeatherRequest.__table__
airports = Airport.__table__
observations = AviationWeatherObservation.__table__
tafs = AviationTaf.__table__


class AviationWeatherError(CollectionError):
    """A collector failure with a safe, structured reason."""


@dataclass(frozen=True)
class WeatherBatch:
    product: str
    records: list[WeatherRecord | TafRecord]
    stations: set[str]
    invalid: int

    @property
    def valid_stations(self) -> set[str]:
        return {record.icao for record in self.records}


def build_url(product: str, codes: list[str], metar_lookback_hours: int) -> str:
    identifiers = ",".join(codes)
    if product == "metar":
        return (
            f"{ORIGIN}{METAR_PATH}?ids={identifiers}"
            f"&format=json&hours={metar_lookback_hours}"
        )
    return f"{ORIGIN}{TAF_PATH}?ids={identifiers}&format=json"


def retry_after_seconds(header: str | None, now: datetime) -> int | None:
    if not header:
        return None
    value = header.strip()
    if value.isascii() and value.isdecimal():
        return max(1, int(value))
    try:
        parsed = parsedate_to_datetime(value)
    except ValueError, TypeError, OverflowError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return max(1, int((parsed - now).total_seconds()))


async def fetch_rows(
    client: httpx.AsyncClient,
    product: str,
    codes: list[str],
    *,
    timeout: float,
    attempts: int,
    metar_lookback_hours: int,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    jitter: Callable[[], float] = lambda: random.uniform(0.5, 1.0),
    before_attempt: Callable[[], None] | None = None,
    on_throttled: Callable[[str | None], None] | None = None,
) -> list[object]:
    """Download provider rows with bounded retries, jitter and Retry-After."""
    url = build_url(product, codes, metar_lookback_hours)
    for attempt in range(attempts):
        delay = min(30.0, 0.5 * 2**attempt) * jitter()
        if before_attempt is not None:
            before_attempt()
        try:
            async with (
                asyncio.timeout(timeout),
                client.stream(
                    "GET",
                    url,
                    timeout=timeout,
                    follow_redirects=False,
                    headers={
                        "User-Agent": USER_AGENT,
                        "Accept": "application/json",
                    },
                ) as response,
            ):
                status = response.status_code
                if status == 204:
                    return []
                if on_throttled is not None and (
                    status == 429
                    or (status == 503 and "Retry-After" in response.headers)
                ):
                    on_throttled(response.headers.get("Retry-After"))
                    raise AviationWeatherError(f"http_{status}")
                if status in (408, 429) or 500 <= status <= 599:
                    code = f"http_{status}"
                    retry_after = response.headers.get("Retry-After", "")
                    seconds = retry_after_seconds(retry_after, datetime.now(UTC))
                    if seconds is not None:
                        if seconds > 60:
                            raise AviationWeatherError(code)
                        delay = max(delay, float(seconds))
                elif status != 200:
                    raise AviationWeatherError(f"http_{status}")
                else:
                    body = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        body.extend(chunk)
                        if len(body) > MAX_BYTES:
                            raise AviationWeatherError("payload_too_large")
                    try:
                        payload = json.loads(body)
                    except (ValueError, RecursionError) as error:
                        raise AviationWeatherError("invalid_json") from error
                    if isinstance(payload, dict):
                        # AWC returns a structured error object for invalid requests.
                        raise AviationWeatherError("provider_error")
                    if not isinstance(payload, list):
                        raise AviationWeatherError("unexpected_schema")
                    if len(payload) > MAX_ROWS:
                        raise AviationWeatherError("unexpected_schema")
                    return payload
        except TimeoutError, httpx.TimeoutException:
            code = "timeout"
        except httpx.TransportError:
            code = "transport_error"
        except httpx.DecodingError as error:
            raise AviationWeatherError("invalid_encoding") from error
        if attempt + 1 == attempts:
            raise AviationWeatherError(code)
        logger.info(
            "aviation_weather_retry product=%s attempt=%d reason=%s delay_seconds=%.1f",
            product,
            attempt + 1,
            code,
            delay,
        )
        await sleep(delay)
    raise ValueError("Collection requires at least one attempt")


def normalize_rows(
    product: str, rows: list[object], collected_at: datetime
) -> WeatherBatch:
    accepted: dict[tuple, WeatherRecord | TafRecord] = {}
    stations: set[str] = set()
    invalid = 0
    for row in rows:
        try:
            if product == "metar":
                record = normalize_metar(row, collected_at)
                key = (record.icao, record.observation_time, record.report_type)
                previous = accepted.get(key)
                # A correction replaces the observation; otherwise the newest
                # report wins and an equal duplicate is ignored.
                if previous is None or (
                    isinstance(previous, WeatherRecord)
                    and isinstance(record, WeatherRecord)
                    and (
                        record.is_correction
                        or not previous.is_correction
                        and (record.report_time or record.observation_time)
                        > (previous.report_time or previous.observation_time)
                    )
                ):
                    accepted[key] = record
            else:
                record = normalize_taf(row, collected_at)
                key = (record.icao, record.issued_at)
                previous = accepted.get(key)
                if previous is None or len(record.raw_text) >= len(previous.raw_text):
                    accepted[key] = record
        except WeatherDataError:
            invalid += 1
            continue
        stations.add(record.icao)
    return WeatherBatch(product, list(accepted.values()), stations, invalid)


def _metar_values(record: WeatherRecord, collected_at: datetime) -> dict:
    return {
        "icao": record.icao,
        "provider": PROVIDER,
        "report_type": record.report_type,
        "observation_time": record.observation_time,
        "report_time": record.report_time,
        "collected_at": collected_at,
        "raw_text": record.raw_text,
        "is_correction": record.is_correction,
        "wind_direction_deg": record.wind_direction_deg,
        "wind_speed_kt": record.wind_speed_kt,
        "wind_gust_kt": record.wind_gust_kt,
        "wind_variable_from_deg": record.wind_variable_from_deg,
        "wind_variable_to_deg": record.wind_variable_to_deg,
        "visibility_sm": record.visibility_sm,
        "visibility_qualifier": record.visibility_qualifier,
        "temperature_c": record.temperature_c,
        "dewpoint_c": record.dewpoint_c,
        "altimeter_hpa": record.altimeter_hpa,
        "sea_level_pressure_hpa": record.sea_level_pressure_hpa,
        "cloud_layers": record.cloud_layers,
        "ceiling_ft_agl": record.ceiling_ft_agl,
        "vertical_visibility_ft": record.vertical_visibility_ft,
        "weather_phenomena": record.weather_phenomena,
        "flight_category": record.flight_category,
        "flight_category_source": record.flight_category_source,
        "source_metadata": record.source_metadata,
        "normalization_version": NORMALIZATION_VERSION,
    }


def _taf_values(record: TafRecord, collected_at: datetime) -> dict:
    return {
        "icao": record.icao,
        "provider": PROVIDER,
        "issued_at": record.issued_at,
        "valid_from": record.valid_from,
        "valid_to": record.valid_to,
        "collected_at": collected_at,
        "raw_text": record.raw_text,
        "is_amendment": record.is_amendment,
        "is_correction": record.is_correction,
        "is_cancelled": record.is_cancelled,
        "periods": record.periods,
        "source_metadata": record.source_metadata,
        "normalization_version": NORMALIZATION_VERSION,
    }


def store_batch(connection: Connection, batch: WeatherBatch) -> None:
    now = connection.execute(select(func.now())).scalar_one()
    if batch.product == "metar":
        for group in batched(batch.records, 200, strict=False):
            rows = [
                _metar_values(record, now)
                for record in group
                if isinstance(record, WeatherRecord)
            ]
            if not rows:
                continue
            statement = insert(observations).values(rows)
            connection.execute(
                statement.on_conflict_do_update(
                    index_elements=[
                        observations.c.icao,
                        observations.c.observation_time,
                        observations.c.report_type,
                    ],
                    set_={
                        key: getattr(statement.excluded, key)
                        for key in rows[0]
                        if key not in {"icao", "observation_time", "report_type"}
                    },
                    where=(
                        statement.excluded.is_correction.is_(True)
                        | (
                            observations.c.is_correction.is_(False)
                            & (
                                func.coalesce(
                                    statement.excluded.report_time,
                                    statement.excluded.observation_time,
                                )
                                > func.coalesce(
                                    observations.c.report_time,
                                    observations.c.observation_time,
                                )
                            )
                        )
                    ),
                )
            )
    else:
        for group in batched(batch.records, 200, strict=False):
            rows = [
                _taf_values(record, now)
                for record in group
                if isinstance(record, TafRecord)
            ]
            if not rows:
                continue
            statement = insert(tafs).values(rows)
            connection.execute(
                statement.on_conflict_do_update(
                    index_elements=[tafs.c.icao, tafs.c.issued_at],
                    set_={
                        key: getattr(statement.excluded, key)
                        for key in rows[0]
                        if key not in {"icao", "issued_at"}
                    },
                    where=statement.excluded.collected_at > tafs.c.collected_at,
                )
            )


def prune_product(
    connection: Connection,
    product: str,
    now: datetime,
    last_pruned_at: datetime | None,
    retention_days: int,
) -> None:
    if last_pruned_at and last_pruned_at + timedelta(hours=1) > now:
        return
    if product == "metar":
        cutoff = now - timedelta(days=retention_days)
        expired = (
            select(observations.c.id)
            .where(observations.c.observation_time < cutoff)
            .order_by(observations.c.observation_time)
            .limit(PRUNE_BATCH)
        )
        removed = connection.execute(
            delete(observations).where(observations.c.id.in_(expired))
        ).rowcount
    else:
        cutoff = now - timedelta(days=retention_days)
        expired = (
            select(tafs.c.id)
            .where(tafs.c.valid_to < cutoff)
            .order_by(tafs.c.valid_to)
            .limit(PRUNE_BATCH)
        )
        removed = connection.execute(
            delete(tafs).where(tafs.c.id.in_(expired))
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
    if max(removed, removed_requests) < PRUNE_BATCH:
        connection.execute(
            update(states).where(states.c.product == product).values(last_pruned_at=now)
        )


def _state_row(connection: Connection, product: str) -> None:
    connection.execute(
        insert(states)
        .values(
            product=product,
            provider=PROVIDER,
            consecutive_failures=0,
            last_missing_stations=[],
        )
        .on_conflict_do_nothing(index_elements=[states.c.product])
    )


def _last_valid_at(
    connection: Connection, product: str, codes: list[str]
) -> datetime | None:
    if product == "metar":
        return connection.execute(
            select(func.max(observations.c.observation_time)).where(
                observations.c.icao.in_(codes)
            )
        ).scalar_one_or_none()
    return connection.execute(
        select(func.max(tafs.c.issued_at)).where(tafs.c.icao.in_(codes))
    ).scalar_one_or_none()


def collect_aviation_weather(
    engine: Engine,
    settings: Settings,
    product: str,
    *,
    force: bool = False,
    client: httpx.AsyncClient | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    jitter: Callable[[], float] = lambda: random.uniform(0.5, 1.0),
) -> WeatherOutcome:
    if product not in {"metar", "taf"}:
        return "unknown_product"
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
    codes = list(settings.airports)
    with source_lock(engine, f"{PROVIDER}:{product}") as connection:
        if connection is None:
            return "busy"
        with connection.begin():
            connection.execute(text("SET LOCAL statement_timeout = '5s'"))
            _state_row(connection, product)
            now = connection.execute(select(func.now())).scalar_one()
            state = connection.execute(
                select(states).where(states.c.product == product)
            ).one()
            known = set(
                connection.execute(
                    select(airports.c.icao).where(airports.c.icao.in_(codes))
                ).scalars()
            )
            if not known:
                return "no_airports"
            prune_product(connection, product, now, state.last_pruned_at, retention)
            if not settings.aviation_weather_enabled and not force:
                return "paused"
            if state.cooldown_until is not None and state.cooldown_until > now:
                return "cooldown"
            if (
                not force
                and state.last_attempt_at
                and now - state.last_attempt_at < timedelta(seconds=interval)
            ):
                return "not_due"

        sent = 0

        def reserve() -> None:
            nonlocal sent
            with connection.begin():
                now = connection.execute(select(func.now())).scalar_one()
                cooldown = connection.execute(
                    select(states.c.cooldown_until).where(states.c.product == product)
                ).scalar_one()
                if cooldown is not None and cooldown > now:
                    raise AviationWeatherError("cooldown")
                if sent:
                    latest = connection.execute(
                        select(func.max(requests.c.requested_at)).where(
                            requests.c.provider == PROVIDER
                        )
                    ).scalar_one()
                    if latest and now - latest < timedelta(
                        seconds=settings.aviation_weather_min_request_seconds
                    ):
                        raise AviationWeatherError("rate_limited")
                used = connection.execute(
                    select(func.count()).where(
                        requests.c.provider == PROVIDER,
                        requests.c.requested_at > now - BUDGET_WINDOW,
                    )
                ).scalar_one()
                if used >= settings.aviation_weather_daily_budget:
                    raise AviationWeatherError("budget_exhausted")
                connection.execute(
                    insert(requests).values(
                        provider=PROVIDER,
                        product=product,
                        requested_at=now,
                    )
                )
                if not sent:
                    connection.execute(
                        update(states)
                        .where(states.c.product == product)
                        .values(last_attempt_at=now, last_error=None)
                    )
                sent += 1

        def record_cooldown(header: str | None) -> None:
            with connection.begin():
                now = connection.execute(select(func.now())).scalar_one()
                seconds = retry_after_seconds(header, now) or 3600
                until = now + timedelta(seconds=min(max(seconds, 60), 86400))
                connection.execute(
                    update(states)
                    .where(states.c.product == product)
                    .values(
                        cooldown_until=func.greatest(
                            func.coalesce(states.c.cooldown_until, until), until
                        )
                    )
                )

        async def download() -> list[object]:
            if client is not None:
                return await fetch_rows(
                    client,
                    product,
                    codes,
                    timeout=settings.aviation_weather_timeout_seconds,
                    attempts=settings.collector_max_attempts,
                    metar_lookback_hours=settings.aviation_metar_lookback_hours,
                    sleep=sleep,
                    jitter=jitter,
                    before_attempt=reserve,
                    on_throttled=record_cooldown,
                )
            async with httpx.AsyncClient(trust_env=False) as transport:
                return await fetch_rows(
                    transport,
                    product,
                    codes,
                    timeout=settings.aviation_weather_timeout_seconds,
                    attempts=settings.collector_max_attempts,
                    metar_lookback_hours=settings.aviation_metar_lookback_hours,
                    sleep=sleep,
                    jitter=jitter,
                    before_attempt=reserve,
                    on_throttled=record_cooldown,
                )

        try:
            rows = asyncio.run(download())
            if not rows:
                if product == "taf":
                    # Not every airport publishes a TAF. An empty successful
                    # response is a valid zero-station result, not an outage;
                    # the previous forecast remains readable.
                    with connection.begin():
                        now = connection.execute(select(func.now())).scalar_one()
                        connection.execute(
                            update(states)
                            .where(states.c.product == product)
                            .values(
                                last_success_at=now,
                                last_valid_at=_last_valid_at(
                                    connection, product, codes
                                ),
                                last_error=None,
                                consecutive_failures=0,
                                last_station_count=0,
                                last_missing_stations=sorted(known),
                                cooldown_until=None,
                            )
                        )
                    logger.info(
                        "aviation_weather_collected product=taf records=0 "
                        "stations=0 invalid=0 missing=%d",
                        len(known),
                    )
                    return "collected"
                raise AviationWeatherError("empty_response")
            batch = normalize_rows(product, rows, datetime.now(UTC))
            if not batch.records:
                raise AviationWeatherError("no_usable_reports")
            missing = sorted(known - batch.valid_stations)
            with connection.begin():
                connection.execute(text("SET LOCAL statement_timeout = '10s'"))
                store_batch(connection, batch)
                now = connection.execute(select(func.now())).scalar_one()
                connection.execute(
                    update(states)
                    .where(states.c.product == product)
                    .values(
                        last_success_at=now,
                        last_valid_at=_last_valid_at(connection, product, codes),
                        last_error=None,
                        consecutive_failures=0,
                        last_station_count=len(batch.valid_stations),
                        last_missing_stations=missing,
                        cooldown_until=None,
                    )
                )
                prune_product(
                    connection,
                    product,
                    now,
                    None,
                    retention,
                )
        except (AviationWeatherError, WeatherDataError) as error:
            if connection.invalidated:
                raise
            reason = str(error) or "collection_error"
            if reason in {"cooldown", "rate_limited", "budget_exhausted"}:
                return reason  # type: ignore[return-value]
            with connection.begin():
                connection.execute(
                    update(states)
                    .where(states.c.product == product)
                    .values(
                        last_error=reason[:64],
                        consecutive_failures=states.c.consecutive_failures + 1,
                        last_missing_stations=[],
                    )
                )
            logger.warning(
                "aviation_weather_failed product=%s reason=%s", product, reason
            )
            return "failed"

    logger.info(
        "aviation_weather_collected product=%s records=%d stations=%d invalid=%d missing=%d",
        product,
        len(batch.records),
        len(batch.valid_stations),
        batch.invalid,
        len(missing),
    )
    return "collected"
