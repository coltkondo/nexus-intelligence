"""Bounded STORM HTTP transport with conditional requests and cache headers.

STORM needs response headers (provider cache windows, Retry-After, ETag) and
non-JSON payloads (WMS XML). The ATLAS/SKYLINE transport in
``app.collectors.base`` intentionally exposes only decoded JSON, so STORM keeps
its own small transport and reuses the shared ``CollectionError`` contract.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import httpx

from app.collectors.base import CollectionError

logger = logging.getLogger(__name__)
MAX_BYTES = 8 * 1024 * 1024
MAX_RETRY_AFTER_SECONDS = 30
DEFAULT_CACHE_CAP_SECONDS = 3600


@dataclass(frozen=True)
class FetchResult:
    payload: bytes
    headers: dict[str, str]
    fetched_at: datetime
    not_modified: bool
    duration_ms: int


def _http_date(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = parsedate_to_datetime(value.strip())
    except ValueError, TypeError, OverflowError:
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    try:
        return parsed.astimezone(UTC)
    except OverflowError, ValueError:
        return None


def retry_after_seconds(header: object, now: datetime) -> int | None:
    """Parse Retry-After seconds or an HTTP date into a bounded delay."""
    if not isinstance(header, str) or not header.strip():
        return None
    value = header.strip()
    if value.isascii() and value.isdecimal():
        try:
            return max(1, int(value))
        except OverflowError, ValueError:
            return None
    parsed = _http_date(value)
    if parsed is None:
        return None
    try:
        return max(1, int((parsed - now).total_seconds()))
    except OverflowError, ValueError:
        return None


def cache_expiry(
    headers: Mapping[str, str],
    now: datetime,
    *,
    max_seconds: int = DEFAULT_CACHE_CAP_SECONDS,
) -> datetime | None:
    """Return when a provider response may be reused, capped by our cadence.

    ``no-store``/``no-cache`` return ``None`` so the next scheduled poll runs.
    """
    control = headers.get("cache-control", "")
    directives = [item.strip().lower() for item in control.split(",") if item.strip()]
    if any(item in {"no-store", "no-cache"} for item in directives):
        return None
    for directive in directives:
        if not directive.startswith("max-age="):
            continue
        try:
            seconds = int(directive.split("=", 1)[1])
        except ValueError, IndexError:
            continue
        if seconds < 0:
            return None
        return now + timedelta(seconds=min(seconds, max_seconds))
    expires = _http_date(headers.get("expires"))
    if expires is None:
        return None
    if expires <= now:
        return None
    return min(expires, now + timedelta(seconds=max_seconds))


@dataclass(frozen=True)
class SyncFetchResult:
    body: bytes
    headers: dict[str, str]
    duration_ms: int


class SyncFetchError(CollectionError):
    """A bounded synchronous provider fetch failed safely."""


def fetch_sync_bounded(
    client: httpx.Client,
    url: str,
    *,
    timeout: float,
    headers: Mapping[str, str],
    max_bytes: int,
    allowed_hosts: frozenset[str],
    expected_content_type: str | None = None,
) -> SyncFetchResult:
    """Fetch a provider resource without redirects, proxies or unbounded reads.

    The caller may keep a pooled client, but every response is streamed and
    rejected as soon as it crosses ``max_bytes``. Provider supplied URLs must
    pass the caller's exact host allowlist; a redirect is never followed.
    """
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError as error:
        raise SyncFetchError("origin_not_allowed") from error
    host = (parts.hostname or "").lower()
    if (
        parts.scheme != "https"
        or host not in allowed_hosts
        or parts.username
        or parts.password
        or port not in (None, 443)
        or not parts.path.startswith("/")
    ):
        raise SyncFetchError("origin_not_allowed")
    started = time.monotonic()
    try:
        with client.stream(
            "GET",
            url,
            headers=dict(headers),
            timeout=timeout,
            follow_redirects=False,
        ) as response:
            if response.status_code != 200:
                raise SyncFetchError(f"http_{response.status_code}")
            content_type = (
                response.headers.get("content-type", "").split(";")[0].strip().lower()
            )
            if expected_content_type and content_type != expected_content_type:
                raise SyncFetchError("unexpected_content_type")
            declared = response.headers.get("content-length", "").strip()
            if (
                declared.isascii()
                and declared.isdecimal()
                and int(declared) > max_bytes
            ):
                raise SyncFetchError("payload_too_large")
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes():
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise SyncFetchError("payload_too_large")
                chunks.append(chunk)
    except SyncFetchError:
        raise
    except httpx.TimeoutException as error:
        raise SyncFetchError("timeout") from error
    except httpx.HTTPError as error:
        raise SyncFetchError("transport_error") from error
    body = b"".join(chunks)
    if not body:
        raise SyncFetchError("empty_payload")
    return SyncFetchResult(
        body=body,
        headers=dict(response.headers),
        duration_ms=max(0, round((time.monotonic() - started) * 1000)),
    )


async def fetch(
    client: httpx.AsyncClient,
    url: str,
    *,
    timeout: float,
    attempts: int,
    headers: Mapping[str, str],
    etag: str | None = None,
    last_modified: str | None = None,
    max_bytes: int = MAX_BYTES,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    before_attempt: Callable[[], None] | None = None,
    on_throttled: Callable[[str | None], None] | None = None,
    on_headers: Callable[[Mapping[str, str]], None] | None = None,
) -> FetchResult:
    """GET a provider resource with bounded retries, jitter and Retry-After."""
    request_headers = {
        **headers,
        **({"If-None-Match": etag} if etag else {}),
        **({"If-Modified-Since": last_modified} if last_modified else {}),
    }
    for attempt in range(attempts):
        delay = 0.5 * 2**attempt
        if before_attempt is not None:
            before_attempt()
        started = time.monotonic()
        try:
            async with (
                asyncio.timeout(timeout),
                client.stream(
                    "GET",
                    url,
                    timeout=timeout,
                    follow_redirects=False,
                    headers=request_headers,
                ) as response,
            ):
                status = response.status_code
                now = datetime.now(UTC)
                if status == 304:
                    if on_headers is not None:
                        on_headers(response.headers)
                    return FetchResult(
                        payload=b"",
                        headers=dict(response.headers),
                        fetched_at=now,
                        not_modified=True,
                        duration_ms=int((time.monotonic() - started) * 1000),
                    )
                if on_throttled is not None and (
                    status == 429
                    or (status == 503 and "Retry-After" in response.headers)
                ):
                    on_throttled(response.headers.get("Retry-After"))
                    raise CollectionError(f"http_{status}")
                if status in (408, 429) or 500 <= status <= 599:
                    code = f"http_{status}"
                    seconds = retry_after_seconds(
                        response.headers.get("Retry-After"), now
                    )
                    if seconds is not None:
                        if seconds > MAX_RETRY_AFTER_SECONDS:
                            raise CollectionError(code)
                        delay = max(delay, float(seconds))
                elif status != 200:
                    raise CollectionError(f"http_{status}")
                else:
                    body = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        body.extend(chunk)
                        if len(body) > max_bytes:
                            raise CollectionError("payload_too_large")
                    if on_headers is not None:
                        on_headers(response.headers)
                    return FetchResult(
                        payload=bytes(body),
                        headers=dict(response.headers),
                        fetched_at=now,
                        not_modified=False,
                        duration_ms=int((time.monotonic() - started) * 1000),
                    )
        except TimeoutError, httpx.TimeoutException:
            code = "timeout"
        except httpx.TransportError:
            code = "transport_error"
        except httpx.DecodingError as error:
            raise CollectionError("invalid_encoding") from error

        if attempt + 1 == attempts:
            raise CollectionError(code)
        logger.info(
            "storm_provider_retry attempt=%d reason=%s delay_seconds=%.1f",
            attempt + 1,
            code,
            delay,
        )
        await sleep(delay)
    raise ValueError("Collection requires at least one attempt")
