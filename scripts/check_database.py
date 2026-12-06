"""Run against an isolated local Compose project using the worker's credentials."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from geoalchemy2.functions import ST_SRID, ST_MakePoint, ST_SetSRID
from sqlalchemy import select, text

from app.api import database_ready
from app.config import Settings
from app.db import make_engine
from app.worker import JOB_NAME, heartbeat_is_fresh, record_heartbeat

settings = Settings()
engine = make_engine(settings)

try:
    assert database_ready(engine)
    assert heartbeat_is_fresh(engine, settings.worker_interval_seconds)
    with engine.connect() as connection:
        assert (
            connection.execute(
                select(ST_SRID(ST_SetSRID(ST_MakePoint(0, 0), 4326)))
            ).scalar_one()
            == 4326
        )
        assert (
            connection.execute(text("SELECT current_user")).scalar_one() == "nexus_app"
        )
        assert not connection.execute(
            text("SELECT has_schema_privilege('nexus', 'CREATE')")
        ).scalar_one()
        assert not connection.execute(
            text("SELECT has_table_privilege('nexus.alembic_version', 'UPDATE')")
        ).scalar_one()

        # Pick a stable older slot so the live scheduler cannot win the probe's race.
        period, slot = connection.execute(
            text("""
                SELECT period, slot
                FROM generate_series(3500, 3600) AS periods(period)
                CROSS JOIN LATERAL (
                    SELECT date_bin(make_interval(secs => period), now(), TIMESTAMPTZ '2000-01-01 00:00:00+00') AS slot
                ) AS candidate
                WHERE slot BETWEEN now() - INTERVAL '45 minutes' AND now() - INTERVAL '5 minutes'
                  AND NOT EXISTS (
                    SELECT 1 FROM nexus.worker_runs
                    WHERE job_name = :job_name AND scheduled_at = candidate.slot
                  )
                LIMIT 1
            """),
            {"job_name": JOB_NAME},
        ).one()

    barrier = Barrier(4, timeout=5)

    def compete(_attempt: int) -> bool:
        barrier.wait()
        return record_heartbeat(engine, period)

    try:
        with ThreadPoolExecutor(max_workers=4) as workers:
            assert sum(workers.map(compete, range(4))) == 1
        assert not record_heartbeat(engine, period)
    finally:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "DELETE FROM nexus.worker_runs WHERE job_name = :job_name AND scheduled_at = :slot"
                ),
                {"job_name": JOB_NAME, "slot": slot},
            )
finally:
    engine.dispose()

print(
    "PostGIS, Alembic readiness, runtime grants, fresh heartbeat, and concurrent scheduler claims verified."
)
