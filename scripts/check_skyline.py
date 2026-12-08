"""Recorded adsb.lol fixture checks on a disposable Compose database."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep
from types import SimpleNamespace

import httpx
from sqlalchemy import func, select, text

from app.collectors.adsb_lol import AdsbLolAdapter
from app.collectors.base import source_lock
from app.collectors.skyline import (
    collect_skyline,
    latest,
    positions,
    prune_history,
    region_snapshots,
    regions,
    requests,
    sync_regions,
)
from app.config import Settings
from app.db import make_engine
from app.skyline import source_health
from app.skyline_config import PROVIDER


def main():
    settings = Settings()
    assert not settings.skyline_enabled, "SKYLINE must be disabled in the fixture stack"
    engine = make_engine(settings)
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(requests)) == 0
    assert sync_regions(engine, settings.skyline_regions)
    live = settings.model_copy(
        update={"skyline_enabled": True, "skyline_daily_budget": 3}
    )
    fixture = json.loads(Path("/tmp/nexus-adsb-fixture.json").read_text())
    now = datetime.now(UTC)
    fixture["now"] = int(now.timestamp() * 1000)
    wire_calls = []

    def run(slug, responses, *, config=live, force=False):
        replies = iter(responses)
        region = next(
            region for region in settings.skyline_regions if region.slug == slug
        )

        def respond(request):
            assert str(request.url) == AdsbLolAdapter(region, 600).url
            wire_calls.append(slug)
            status = next(replies)
            headers = {"Retry-After": "120"} if status == 429 else {}
            return httpx.Response(status, json=fixture, headers=headers)

        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            return collect_skyline(
                engine, config, region_slug=slug, force=force, client=client
            )
        finally:
            asyncio.run(client.aclose())

    with source_lock(engine, PROVIDER) as active_worker:
        assert active_worker is not None
        assert run("atlanta", [], force=True) == "busy"
    assert run("atlanta", [200]) == "collected"
    assert run("atlanta", []) == "not_due"
    assert run("washington-dc", [503, 200]) == "collected"
    assert wire_calls == ["atlanta", "washington-dc", "washington-dc"]
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(positions)) == 2
        assert connection.scalar(select(func.count()).select_from(latest)) == 4
        assert connection.scalar(select(func.count()).select_from(requests)) == 3
        assert (
            connection.scalar(select(func.count()).select_from(region_snapshots)) == 2
        )
        snapshot = connection.execute(
            select(
                region_snapshots.c.total,
                region_snapshots.c.airborne,
                region_snapshots.c.on_ground,
            ).where(region_snapshots.c.region_slug == "washington-dc")
        ).one()
        assert tuple(snapshot) == (2, 1, 1)
        assert list(
            connection.scalars(
                select(func.distinct(func.ST_SRID(positions.c.location)))
            )
        ) == [4326]
        assert not connection.scalar(
            text("SELECT has_table_privilege('nexus.skyline_positions', 'UPDATE')")
        )
        assert not connection.scalar(
            text("SELECT has_table_privilege('nexus.skyline_requests', 'UPDATE')")
        )
        assert not connection.scalar(
            text(
                "SELECT has_table_privilege('nexus.skyline_region_snapshots', 'UPDATE')"
            )
        )

    engine.dispose()
    engine = make_engine(settings)
    assert run("atlanta", [], force=True) == "quota_exhausted"
    config = live.model_copy(update={"skyline_daily_budget": 5})
    assert run("washington-dc", [429], config=config, force=True) == "failed"
    engine.dispose()
    engine = make_engine(settings)
    assert run("atlanta", [], config=config, force=True) == "cooldown"
    assert len(wire_calls) == 4
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=config))
    )
    with engine.begin() as connection:
        health = source_health(connection, request)
        assert health.state == "cooldown" and health.quota_used == 4
        assert health.cooldown_until >= now + timedelta(minutes=2)
        status = {region.slug: region for region in health.regions}
        assert status["atlanta"].freshness == "fresh"
        assert status["washington-dc"].freshness == "stale"
        assert status["washington-dc"].consecutive_failures == 1
        assert status["washington-dc"].last_success_at is not None
        assert connection.scalar(select(func.count()).select_from(latest)) == 4

        dc = next(
            region
            for region in settings.skyline_regions
            if region.slug == "washington-dc"
        )
        adapter = AdsbLolAdapter(dc, 600)
        data = adapter.normalize(fixture).records
        older = now - timedelta(days=8)
        # Archive a fix from eight days ago, then restore the current DC snapshot.
        adapter.store(
            connection,
            [replace(data[0], identifier="a00003", observed_at=older)],
            older,
        )
        assert connection.scalar(select(func.count()).select_from(positions)) == 3
        connection.execute(
            region_snapshots.insert().values(
                region_slug="atlanta",
                collected_at=older,
                total=1,
                airborne=1,
                on_ground=0,
                ground_status_unknown=0,
            )
        )
        assert (
            connection.scalar(select(func.count()).select_from(region_snapshots)) == 3
        )
        prune_history(connection, now, None, retention_days=7)
        assert connection.scalar(select(func.count()).select_from(positions)) == 2
        assert connection.scalar(select(func.count()).select_from(latest)) == 2
        assert (
            connection.scalar(select(func.count()).select_from(region_snapshots)) == 2
        )
        adapter.store(connection, data, now)

    with httpx.Client(base_url="http://api:8000", trust_env=False) as api:

        def get(route, **params):
            return (
                api.get(f"/api/skyline{route}", params=params).raise_for_status().json()
            )

        assert len(get("/regions")["regions"]) == 2
        assert get("/aircraft", limit=1, offset=1)["total"] == 2
        assert get("/aircraft", region="atlanta")["total"] == 2
        assert get("/aircraft", bbox="-78,39,-77,40")["total"] == 1
        assert get("/aircraft", bbox="-84,33,-83,34")["total"] == 0
        assert get("/aircraft", bbox="170,30,-77.5,45")["total"] == 1
        assert (
            get("/aircraft", q="test1", min_speed_mps=100, min_altitude_m=1700)["total"]
            == 1
        )
        assert get("/aircraft", q="%")["total"] == 0
        detail = get("/aircraft/A00001")
        assert detail["active_regions"] == ["atlanta", "washington-dc"]
        assert detail["stale"]
        assert len(get("/aircraft/a00001/trail", hours=1)["points"]) == 1
        assert api.get("/api/skyline/aircraft/a00003").status_code == 404
        map_data = api.get(
            "/api/skyline/geojson", params={"q": "test1"}
        ).raise_for_status()
        assert map_data.headers["Content-Type"] == "application/geo+json"
        assert map_data.json()["features"][0]["geometry"]["coordinates"] == [
            -77.84,
            39.24,
        ]
        assert map_data.json()["attribution"] and map_data.json()["license_url"]
        assert get("/geojson", limit=1)["truncated"]
        summary = get("/summary", region="washington-dc")
        assert (summary["total"], summary["airborne"], summary["on_ground"]) == (
            2,
            1,
            1,
        )
        history = get("/history", region="washington-dc", hours=24)
        assert history["region"] == "washington-dc"
        assert history["points"][-1]["total"] == 2
        assert history["points"][-1]["airborne"] == 1
        assert history["points"][-1]["on_ground"] == 1
        assert history["points"][-1]["regions"] == 1
        assert history["bucket_seconds"] is None
        assert history["monitored_regions"] == 2
        combined = get("/history", hours=24)
        assert combined["region"] is None
        assert combined["bucket_seconds"] == settings.skyline_interval_seconds
        assert combined["monitored_regions"] == 2
        assert combined["points"][-1]["total"] == 4
        assert combined["points"][-1]["regions"] == 2
        with engine.begin() as connection:
            connection.execute(
                regions.insert().values(
                    slug="retired",
                    name="Retired area",
                    latitude=0.0,
                    longitude=0.0,
                    radius_nm=10,
                    enabled=False,
                )
            )
            connection.execute(
                region_snapshots.insert().values(
                    region_slug="retired",
                    collected_at=now,
                    total=5,
                    airborne=5,
                    on_ground=0,
                    ground_status_unknown=0,
                )
            )
        assert get("/history", hours=24)["points"][-1]["total"] == 4
        assert api.get("/api/skyline/history?region=retired").status_code == 404
        cycle = (now - timedelta(hours=2)).replace(second=0, microsecond=0)
        with engine.begin() as connection:
            connection.execute(
                region_snapshots.insert(),
                [
                    {
                        "region_slug": "atlanta",
                        "collected_at": cycle,
                        "total": 2,
                        "airborne": 1,
                        "on_ground": 1,
                        "ground_status_unknown": 0,
                    },
                    {
                        "region_slug": "washington-dc",
                        "collected_at": cycle + timedelta(seconds=1),
                        "total": 3,
                        "airborne": 2,
                        "on_ground": 1,
                        "ground_status_unknown": 0,
                    },
                ],
            )
        combined = get("/history", hours=24)
        assert sum(point["total"] == 5 for point in combined["points"]) == 1
        assert (
            next(point for point in combined["points"] if point["total"] == 5)[
                "regions"
            ]
            == 2
        )
        source = get("/source")
        assert source["state"] == "paused" and source["quota_used"] == 4
        assert source["last_success_at"] and source["cooldown_until"]
        for path in (
            "/aircraft?limit=201",
            "/aircraft?bbox=0,-100,1,0",
            "/aircraft?min_speed_mps=100&max_speed_mps=99",
            "/aircraft/a00001/trail?hours=169",
            "/history?hours=169",
            "/history?limit=9",
        ):
            assert api.get(f"/api/skyline{path}").status_code == 422
        assert api.get("/api/skyline/aircraft?region=unknown").status_code == 404
        assert api.get("/api/skyline/history?region=unknown").status_code == 404
        with engine.begin() as connection:
            connection.execute(
                region_snapshots.insert(),
                [
                    {
                        "region_slug": "atlanta",
                        "collected_at": now - timedelta(minutes=40 + index),
                        "total": index,
                        "airborne": index,
                        "on_ground": 0,
                        "ground_status_unknown": 0,
                    }
                    for index in range(12)
                ],
            )
            connection.execute(
                region_snapshots.insert().values(
                    region_slug="atlanta",
                    collected_at=now - timedelta(hours=5),
                    total=2,
                    airborne=1,
                    on_ground=1,
                    ground_status_unknown=0,
                )
            )
        truncated = get("/history", region="atlanta", hours=24, limit=10)
        assert truncated["truncated"] and len(truncated["points"]) == 10
        assert all(point["regions"] == 1 for point in truncated["points"])
        partial = get("/history", hours=24)
        assert partial["monitored_regions"] == 2
        assert any(
            point["total"] == 2 and point["regions"] == 1 for point in partial["points"]
        )
        assert [point["collected_at"] for point in truncated["points"]] == sorted(
            point["collected_at"] for point in truncated["points"]
        )
        assert api.get("/api/ready").is_success
        assert get("/source")["quota_used"] == 4

    changed = [
        region.model_copy(update={"radius_nm": region.radius_nm + 1})
        for region in settings.skyline_regions
    ]
    # The live worker also takes the provider lock while it polls.
    for _ in range(20):
        if sync_regions(engine, changed):
            break
        sleep(0.25)
    else:
        raise AssertionError("sync_regions stayed busy")
    with engine.connect() as connection:
        # Reconfigured regions lose their counts; the disabled region keeps its
        # retained row until the normal retention delete.
        assert [
            tuple(row)
            for row in connection.execute(
                select(region_snapshots.c.region_slug, func.count()).group_by(
                    region_snapshots.c.region_slug
                )
            )
        ] == [("retired", 1)]
        assert connection.scalar(select(func.count()).select_from(latest)) == 0
    engine.dispose()
    print(
        "adsb.lol fixture verified against PostGIS and FastAPI, including worker exclusion, schedules, "
        "deduplication, quota persistence, retries, shared cooldown, stale snapshots, "
        "retention, runtime grants, search, geographic filters, bounded responses, retained regional "
        "counts, disabled-region exclusion, collection-interval combining and coverage resets."
    )


if __name__ == "__main__":
    main()
