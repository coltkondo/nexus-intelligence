import argparse
import logging
import signal
from threading import Event

from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.db import make_engine

logger = logging.getLogger(__name__)
JOB_NAME = "scheduler.heartbeat"
SLOT = "date_bin(make_interval(secs => :period), now(), TIMESTAMPTZ '2000-01-01 00:00:00+00')"


def record_heartbeat(engine: Engine, period: int) -> bool:
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL statement_timeout = '5s'"))
        inserted = connection.execute(
            text(f"""
                INSERT INTO nexus.worker_runs (job_name, scheduled_at)
                VALUES (:job_name, {SLOT})
                ON CONFLICT (job_name, scheduled_at) DO NOTHING
                RETURNING scheduled_at
            """),
            {"job_name": JOB_NAME, "period": period},
        ).scalar_one_or_none()
        if inserted is not None:
            connection.execute(
                text("""
                    DELETE FROM nexus.worker_runs
                    WHERE job_name = :job_name AND scheduled_at < now() - INTERVAL '7 days'
                """),
                {"job_name": JOB_NAME},
            )
    return inserted is not None


def heartbeat_is_fresh(engine: Engine, period: int) -> bool:
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL statement_timeout = '2s'"))
        return bool(
            connection.execute(
                text("""
                    SELECT EXISTS (
                        SELECT 1 FROM nexus.worker_runs
                        WHERE job_name = :job_name
                        AND scheduled_at >= now() - make_interval(secs => :max_age)
                    )
                """),
                {"job_name": JOB_NAME, "max_age": 2 * period + 5},
            ).scalar_one()
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the NEXUS scheduler")
    parser.add_argument(
        "--check", action="store_true", help="Check recent scheduler activity"
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    settings = Settings()
    engine = make_engine(settings)
    period = settings.worker_interval_seconds
    try:
        if args.check:
            try:
                return 0 if heartbeat_is_fresh(engine, period) else 1
            except SQLAlchemyError as error:
                logger.warning(
                    "Scheduler health check failed (%s)", type(error).__name__
                )
                return 1

        stopping = Event()

        def stop(_signum: int, _frame: object) -> None:
            stopping.set()

        signal.signal(signal.SIGINT, stop)
        signal.signal(signal.SIGTERM, stop)
        logger.info("Scheduler started with a %s-second interval", period)
        while not stopping.is_set():
            try:
                if record_heartbeat(engine, period):
                    logger.info("Scheduler heartbeat recorded")
            except SQLAlchemyError as error:
                logger.warning("Scheduler heartbeat failed (%s)", type(error).__name__)
            stopping.wait(5)
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
