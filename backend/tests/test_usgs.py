import asyncio
import json
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from app.collectors.base import CollectionError, download_json
from app.collectors.usgs import USGS_FEED, UsgsAdapter
from app.earthquakes import Filters, bounds


@pytest.fixture
def feed():
    return json.loads((Path(__file__).parent / "fixtures/usgs.json").read_text())


def test_parses_geojson_axes_milliseconds_and_metadata(feed):
    batch = UsgsAdapter().normalize(feed)
    point = batch.records[0]
    assert (point.longitude, point.latitude, point.depth_km) == (179.5, 45, 12)
    assert point.occurred_at == datetime(2026, 1, 1, 12, tzinfo=UTC)
    assert point.source_updated_at == datetime(2026, 1, 1, 12, 5, tzinfo=UTC)
    assert point.source_metadata == {"status": "reviewed", "magType": "mb"}
    assert batch.invalid_count == 0


def test_missing_optional_values_and_unsafe_link(feed):
    point = UsgsAdapter().normalize(feed).records[2]
    assert (
        point.magnitude
        is point.depth_km
        is point.place
        is point.source_updated_at
        is None
    )
    assert (
        point.source_url
        == "https://earthquake.usgs.gov/earthquakes/eventpage/fixture-center"
    )


@pytest.mark.parametrize(
    "coordinates",
    [[45, 179.5], [181, 36], [10, -91], [True, 1], [float("nan"), 1], [10]],
)
def test_invalid_coordinates_are_skipped_without_discarding_valid_features(
    feed, coordinates
):
    feed["features"][0]["geometry"]["coordinates"] = coordinates
    batch = UsgsAdapter().normalize(feed)
    assert batch.invalid_count == 1
    assert len(batch.records) == 2


def test_missing_required_data_rejected_and_other_event_types_ignored(feed):
    del feed["features"][0]["properties"]["time"]
    feed["features"][1]["properties"]["type"] = "quarry blast"
    batch = UsgsAdapter().normalize(feed)
    assert batch.invalid_count == 1
    assert [item.source_event_id for item in batch.records] == ["fixture-center"]
    feed["features"] = feed["features"][:1]
    with pytest.raises(CollectionError, match="no_valid_features"):
        UsgsAdapter().normalize(feed)


def test_duplicate_uses_newest_update(feed):
    latest = deepcopy(feed["features"][0])
    latest["properties"]["updated"] += 1000
    latest["properties"]["mag"] = 4.8
    feed["features"].insert(0, latest)
    batch = UsgsAdapter().normalize(feed)
    assert len(batch.records) == 3
    assert batch.records[0].magnitude == 4.8


def test_retry_is_bounded_and_has_exponential_delays(feed):
    statuses = iter([503, 429, 200])
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(next(statuses), json=feed)
            )
        ) as client:
            return await download_json(client, USGS_FEED, 1, 3, sleep)

    assert asyncio.run(run()) == feed
    assert waits == [0.5, 1.0]


@pytest.mark.parametrize(
    ("status", "retry_after", "expected"),
    [(503, None, 3), (404, None, 1), (429, "120", 1), (302, None, 1)],
)
def test_outage_and_non_retriable_responses_stop(status, retry_after, expected):
    calls = []

    def respond(request):
        calls.append(str(request.url))
        return httpx.Response(
            status,
            headers={
                "Location": "https://example.invalid/",
                **({"Retry-After": retry_after} if retry_after else {}),
            },
        )

    async def sleep(_seconds):
        return None

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await download_json(client, USGS_FEED, 1, 3, sleep)

    with pytest.raises(CollectionError, match=f"http_{status}"):
        asyncio.run(run())
    assert calls == [USGS_FEED] * expected


def test_total_request_deadline():
    async def respond(_request):
        await asyncio.sleep(3)
        return httpx.Response(200, json={})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await download_json(client, USGS_FEED, 0.01, 1)

    with pytest.raises(CollectionError, match="timeout"):
        asyncio.run(run())


@pytest.mark.parametrize(
    "value", ["1,5,3,2", "181,0,30,1", "nan,0,2,3", "1,2,1,4", "9,1,2"]
)
def test_invalid_bounding_boxes(value):
    with pytest.raises(ValueError):
        bounds(value)


def test_dateline_and_filter_validation():
    assert bounds("170,-60,-170,60") == (170, -60, -170, 60)
    for query in (
        {"min_magnitude": 6, "max_magnitude": 2},
        {"min_depth": 50, "max_depth": 2},
        {"end": "2026-01-01T00:00:00"},
        {"start": "2025-01-01T00:00:00Z", "end": "2026-01-01T00:00:00Z"},
    ):
        with pytest.raises(ValidationError):
            Filters.model_validate(query)
