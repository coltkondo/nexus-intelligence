"""Fixture-only PostGIS/API regression for a disposable stack with polling disabled."""

import asyncio
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import httpx
from sqlalchemy import text

from app.collectors.base import collect
from app.collectors.usgs import USGS_FEED, UsgsAdapter
from app.config import Settings
from app.db import make_engine
from app.earthquakes import source_health


def main():
    settings = Settings()
    assert not settings.usgs_enabled, (
        "Use a disposable fixture stack with USGS polling disabled"
    )
    engine = make_engine(settings)
    adapter = UsgsAdapter(300)
    feed = json.loads(Path("/tmp/nexus-usgs-fixture.json").read_text())

    def run(payload, status=200, force=True):
        def respond(request):
            assert str(request.url) == USGS_FEED
            return httpx.Response(status, json=payload)

        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            return collect(
                engine, adapter, client=client, timeout=1, attempts=1, force=force
            )
        finally:
            asyncio.run(client.aclose())

    assert run(feed) == "collected"
    assert run(feed, force=False) == "not_due"
    with engine.connect() as connection:
        original = connection.execute(
            text(
                "SELECT id, first_observed_at FROM nexus.earthquakes WHERE source_event_id = 'fixture-west'"
            )
        ).one()

    update = deepcopy(feed["features"][0])
    update["properties"]["updated"] += 1000
    update["properties"]["mag"] = 5.1
    assert run({**feed, "features": [update, feed["features"][0]]}) == "collected"
    assert run(feed) == "collected"  # Older snapshots do not roll back the update.
    assert run({}, 503) == "failed"

    engine.dispose()
    with engine.connect() as connection:
        row = connection.execute(
            text("""
            SELECT id, magnitude, first_observed_at, last_observed_at, public.ST_X(location), public.ST_Y(location), public.ST_SRID(location)
            FROM nexus.earthquakes WHERE source_event_id = 'fixture-west'
        """)
        ).one()
        assert (row[0], row[2]) == tuple(original)
        assert row[1] == 5.1 and row[3] >= row[2]
        assert tuple(row[4:]) == (179.5, 45.0, 4326)
        assert (
            connection.execute(
                text(
                    "SELECT count(*) FROM nexus.earthquakes WHERE source_name = 'usgs'"
                )
            ).scalar_one()
            == 3
        )
        request = SimpleNamespace(
            app=SimpleNamespace(
                state=SimpleNamespace(
                    settings=settings.model_copy(update={"usgs_enabled": True})
                )
            )
        )
        health = source_health(request, connection)
        assert (
            health.state == "stale"
            and health.last_success_at
            and health.consecutive_failures == 1
        )
        assert run({**feed, "features": []}) == "collected"
        assert source_health(request, connection).consecutive_failures == 0

    interval = {"start": "2026-01-01T00:00:00Z", "end": "2026-01-02T00:00:00Z"}
    with httpx.Client(base_url="http://api:8000", trust_env=False) as api:

        def get(route, **params):
            return (
                api.get(f"/api/earthquakes{route}", params={**interval, **params})
                .raise_for_status()
                .json()
            )

        assert get("", bbox="170,40,-170,50")["total"] == 2
        assert get("", bbox="170,40,180,50")["total"] == 1
        assert get("", bbox="-5,0,5,20")["total"] == 1
        assert get("", min_magnitude=4, max_depth=20)["items"][0]["id"] == original.id
        assert get("", q="%")["items"][0]["source_event_id"] == "fixture-center"
        assert (
            get("", limit=1, offset=1)["items"][0]["source_event_id"] == "fixture-east"
        )
        assert get("", end="2026-01-01T12:00:00Z")["total"] == 0
        map_data = api.get(
            "/api/earthquakes/geojson", params={**interval, "min_magnitude": 4}
        ).raise_for_status()
        assert map_data.headers["Content-Type"] == "application/geo+json"
        assert map_data.json()["features"][0]["geometry"]["coordinates"] == [179.5, 45]
        summary = get("/summary")
        assert (
            summary["total"] == 3
            and summary["depth_count"] == 2
            and summary["depth_mean_km"] == 22.5
        )
        assert (
            summary["magnitude_bins"]["unknown"] == 1
            and summary["magnitude_bins"]["4_to_6"] == 1
        )
        assert (
            api.get(f"/api/earthquakes/{original.id}")
            .raise_for_status()
            .json()["source_metadata"]["status"]
            == "reviewed"
        )
        assert api.get("/api/earthquakes/9223372036854775807").status_code == 404
        assert api.get("/api/earthquakes", params={"bbox": "nope"}).status_code == 422
        assert api.get("/api/earthquakes", params={"limit": 201}).status_code == 422
        assert (
            api.get("/api/earthquakes/source")
            .raise_for_status()
            .json()["retained_count"]
            == 3
        )
    engine.dispose()
    print(
        "USGS fixtures verified against PostGIS and FastAPI, including deduplication, revision ordering, retention, outages, filtering and the antimeridian."
    )


if __name__ == "__main__":
    main()
