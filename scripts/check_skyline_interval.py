"""Verify combined SKYLINE history at a 120-second interval through HTTP.

Run inside the worker container of the isolated fixture stack after
scripts/check_skyline.py. The stack must include compose.skyline-interval.yaml,
which starts the same API image with NEXUS_SKYLINE_INTERVAL_SECONDS=120. This
deletes retained history for the configured regions, so use it only on the
disposable fixture project.
"""

from datetime import UTC, datetime, timedelta
from time import sleep

import httpx
from sqlalchemy import delete

from app.collectors.skyline import region_snapshots, sync_regions
from app.config import Settings
from app.db import make_engine

INTERVAL_SECONDS = 120
DEFAULT_INTERVAL_SECONDS = 600
POINTS = 12


def get(client: httpx.Client, route: str, **params):
    return client.get(f"/api/skyline{route}", params=params).raise_for_status().json()


def spacing(points: list[dict]) -> list[float]:
    times = [
        datetime.fromisoformat(point["collected_at"].replace("Z", "+00:00"))
        for point in points
    ]
    return [
        (later - earlier).total_seconds()
        for earlier, later in zip(times[:-1], times[1:], strict=True)
    ]


def wait_ready(client: httpx.Client, label: str) -> None:
    for _ in range(60):
        try:
            if client.get("/api/ready").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        sleep(0.5)
    raise AssertionError(f"{label} did not become ready")


def clear_history(connection, slugs: list[str]) -> None:
    connection.execute(
        delete(region_snapshots).where(region_snapshots.c.region_slug.in_(slugs))
    )


def main():
    settings = Settings()
    assert not settings.skyline_enabled, (
        "SKYLINE must be disabled so the worker cannot insert between seed and read"
    )
    slugs = [region.slug for region in settings.skyline_regions]
    target = slugs[0]
    monitored = len(slugs)
    engine = make_engine(settings)
    # Start on a ten-minute boundary so the default API's 600-second buckets
    # group the same rows deterministically.
    anchor = (datetime.now(UTC) - timedelta(hours=1)).replace(second=0, microsecond=0)
    anchor = anchor.replace(minute=anchor.minute - anchor.minute % 10)
    try:
        for _ in range(20):
            if sync_regions(engine, settings.skyline_regions):
                break
            sleep(0.25)
        else:
            raise AssertionError("sync_regions stayed busy")

        with engine.begin() as connection:
            clear_history(connection, slugs)
            connection.execute(
                region_snapshots.insert(),
                [
                    {
                        "region_slug": target,
                        "collected_at": anchor
                        + timedelta(seconds=INTERVAL_SECONDS * index),
                        "total": index + 1,
                        "airborne": index,
                        "on_ground": 1,
                        "ground_status_unknown": 0,
                    }
                    for index in range(POINTS)
                ],
            )

        with (
            httpx.Client(base_url="http://api-interval:8000", trust_env=False) as fast,
            httpx.Client(base_url="http://api:8000", trust_env=False) as default,
        ):
            wait_ready(fast, "120-second API")
            wait_ready(default, "default API")

            assert get(fast, "/source")["poll_interval_seconds"] == INTERVAL_SECONDS
            default_source = get(default, "/source")
            assert (
                default_source["poll_interval_seconds"] == DEFAULT_INTERVAL_SECONDS
            ), (
                "fixture needs the default API at 600 seconds; "
                "unset NEXUS_SKYLINE_INTERVAL_SECONDS before starting it"
            )

            limited = get(fast, "/history", hours=168, limit=10)
            assert limited["bucket_seconds"] == INTERVAL_SECONDS
            assert limited["monitored_regions"] == monitored
            assert limited["truncated"] is True
            assert [point["total"] for point in limited["points"]] == list(
                range(3, POINTS + 1)
            )
            assert all(point["regions"] == 1 for point in limited["points"])
            assert all(
                seconds == INTERVAL_SECONDS for seconds in spacing(limited["points"])
            )

            single = get(fast, "/history", region=target, hours=168, limit=10)
            assert single["bucket_seconds"] is None
            assert single["truncated"] is True
            assert len(single["points"]) == 10

            complete = get(fast, "/history", hours=168, limit=POINTS)
            assert complete["bucket_seconds"] == INTERVAL_SECONDS
            assert complete["truncated"] is False
            assert [point["total"] for point in complete["points"]] == list(
                range(1, POINTS + 1)
            )
            assert all(
                seconds == INTERVAL_SECONDS for seconds in spacing(complete["points"])
            )

            combined = get(default, "/history", hours=168, limit=10)
            assert combined["bucket_seconds"] == DEFAULT_INTERVAL_SECONDS
            assert combined["truncated"] is False
            assert [point["total"] for point in combined["points"]] == [5, 10, 12]
            assert all(
                seconds == DEFAULT_INTERVAL_SECONDS
                for seconds in spacing(combined["points"])
            )
    finally:
        try:
            with engine.begin() as connection:
                clear_history(connection, slugs)
        finally:
            engine.dispose()

    print(
        "SKYLINE history verified through HTTP at a 120-second interval: "
        f"bucket_seconds=120, {POINTS} rows formed {POINTS} buckets, limit=10 returned "
        f"the newest ten with truncated=true, limit={POINTS} returned all without "
        f"truncation, and the default 600-second API grouped the same rows into three "
        f"buckets with {monitored} monitored regions."
    )


if __name__ == "__main__":
    main()
