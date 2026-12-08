import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol

import httpx
from sqlalchemy import Connection, Engine, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.models import CollectionState

logger = logging.getLogger(__name__)
MAX_BYTES = 4 * 1024 * 1024
Outcome = Literal["collected", "failed", "busy", "not_due"]


class CollectionError(Exception):
    """A safe diagnostic code for a failed collection."""


@dataclass(frozen=True)
class Batch[T]:
    records: list[T]
    generated_at: datetime | None
    invalid_count: int


class Adapter[T](Protocol):
    source_name: str
    url: str
    interval_seconds: int

    def normalize(self, payload: object) -> Batch[T]: ...

    def store(
        self, connection: Connection, records: list[T], observed_at: datetime
    ) -> None: ...


async def download_json(
    client: httpx.AsyncClient,
    url: str,
    timeout: float,
    attempts: int,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    *,
    before_attempt: Callable[[], None] | None = None,
    on_throttled: Callable[[str | None], None] | None = None,
    headers: dict[str, str] | None = None,
) -> object:
    for attempt in range(attempts):
        delay = 0.5 * 2**attempt
        if before_attempt is not None:
            before_attempt()
        try:
            async with (
                asyncio.timeout(timeout),
                client.stream(
                    "GET", url, timeout=timeout, follow_redirects=False, headers=headers
                ) as response,
            ):
                status = response.status_code
                if on_throttled is not None and (
                    status == 429
                    or (status == 503 and "Retry-After" in response.headers)
                ):
                    on_throttled(response.headers.get("Retry-After"))
                    raise CollectionError(f"http_{status}")
                if status in (408, 429) or 500 <= status <= 599:
                    code = f"http_{status}"
                    retry_after = response.headers.get("Retry-After", "")
                    # Leave longer publisher cooldowns to the next scheduled poll.
                    if retry_after and (
                        not retry_after.isdecimal()
                        or len(retry_after) > 2
                        or int(retry_after) > 5
                    ):
                        raise CollectionError(code)
                    if retry_after:
                        delay = max(delay, float(retry_after))
                elif status != 200:
                    raise CollectionError(f"http_{status}")
                else:
                    body = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        body.extend(chunk)
                        if len(body) > MAX_BYTES:
                            raise CollectionError("payload_too_large")
                    try:
                        return json.loads(body)
                    except (ValueError, RecursionError) as error:
                        raise CollectionError("invalid_json") from error
        except TimeoutError, httpx.TimeoutException:
            code = "timeout"
        except httpx.TransportError:
            code = "transport_error"
        except httpx.DecodingError as error:
            raise CollectionError("invalid_encoding") from error

        if attempt + 1 == attempts:
            raise CollectionError(code)
        logger.info(
            "collection_retry attempt=%d reason=%s delay_seconds=%s",
            attempt + 1,
            code,
            delay,
        )
        await sleep(delay)
    raise ValueError("Collection requires at least one attempt")


@contextmanager
def source_lock(engine: Engine, source: str) -> Iterator[Connection | None]:
    params = {"lock_name": f"nexus.collector:{source}"}
    with engine.connect() as connection:
        with connection.begin():
            locked = connection.execute(
                text("SELECT pg_try_advisory_lock(hashtextextended(:lock_name, 0))"),
                params,
            ).scalar_one()
        if not locked:
            yield None
            return
        try:
            yield connection
        finally:
            if not connection.invalidated:
                try:
                    with connection.begin():
                        connection.execute(
                            text(
                                "SELECT pg_advisory_unlock(hashtextextended(:lock_name, 0))"
                            ),
                            params,
                        )
                except Exception:
                    connection.invalidate()
                    raise


def collect[T](
    engine: Engine,
    adapter: Adapter[T],
    *,
    timeout: float,
    attempts: int,
    force: bool = False,
    client: httpx.AsyncClient | None = None,
) -> Outcome:
    source = adapter.source_name
    state = CollectionState.__table__

    async def fetch() -> Batch[T]:
        if client is not None:
            return adapter.normalize(
                await download_json(client, adapter.url, timeout, attempts)
            )
        async with httpx.AsyncClient(
            trust_env=False,
            headers={
                "User-Agent": "NEXUS-Intelligence/0.1",
                "Accept": "application/geo+json, application/json",
            },
        ) as transport:
            return adapter.normalize(
                await download_json(transport, adapter.url, timeout, attempts)
            )

    with source_lock(engine, source) as connection:
        if connection is None:
            return "busy"

        with connection.begin():
            now = connection.execute(select(func.now())).scalar_one()
            last_attempt = connection.execute(
                select(state.c.last_attempt_at).where(state.c.source_name == source)
            ).scalar_one_or_none()
            if (
                not force
                and last_attempt
                and now - last_attempt < timedelta(seconds=adapter.interval_seconds)
            ):
                return "not_due"
            started = insert(state).values(source_name=source, last_attempt_at=now)
            connection.execute(
                started.on_conflict_do_update(
                    index_elements=[state.c.source_name],
                    set_={"last_attempt_at": now},
                )
            )

        try:
            batch = asyncio.run(fetch())
            with connection.begin():
                observed_at = connection.execute(select(func.now())).scalar_one()
                adapter.store(connection, batch.records, observed_at)
                connection.execute(
                    update(state)
                    .where(state.c.source_name == source)
                    .values(
                        last_success_at=observed_at,
                        feed_generated_at=batch.generated_at,
                        consecutive_failures=0,
                        last_error=None,
                        last_event_count=len(batch.records),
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
            with connection.begin():
                connection.execute(
                    update(state)
                    .where(state.c.source_name == source)
                    .values(
                        consecutive_failures=state.c.consecutive_failures + 1,
                        total_failures=state.c.total_failures + 1,
                        last_error=reason,
                    )
                )
            logger.warning("collection_failed source=%s reason=%s", source, reason)
            return "failed"

        logger.info(
            "collection_completed source=%s events=%d invalid=%d",
            source,
            len(batch.records),
            batch.invalid_count,
        )
        return "collected"
