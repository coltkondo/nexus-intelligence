import argparse
import logging
import signal
import time
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Event

from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.aviation.collector import collect_aviation_weather
from app.aviation.reference import ensure_bundled_reference
from app.collectors.base import Outcome, collect
from app.collectors.skyline import SkylineOutcome, collect_skyline, sync_regions
from app.collectors.usgs import UsgsAdapter
from app.config import Settings
from app.db import make_engine
from app.storm.collector import (
    collect_alerts,
    collect_forecasts,
    collect_iem_raster,
    collect_nowcoast_raster,
    collect_observations,
    collect_station_metadata,
    sync_locations,
)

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
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--check", action="store_true", help="Check recent scheduler activity"
    )
    action.add_argument(
        "--collect-now",
        choices=["usgs", "skyline", "weather", "storm"],
        help="Run a collection in a local development stack",
    )
    parser.add_argument(
        "--region", help="Monitoring region slug for --collect-now skyline"
    )
    parser.add_argument(
        "--product",
        choices=[
            "metar",
            "taf",
            "alerts",
            "stations",
            "observations",
            "forecasts",
            "raster",
        ],
        help="Product for --collect-now weather or storm",
    )
    parser.add_argument(
        "--location",
        help="STORM location slug for --collect-now storm --product forecasts",
    )
    args = parser.parse_args()
    if (args.region is not None) != (args.collect_now == "skyline"):
        parser.error(
            "--collect-now skyline requires --region, which is exclusive to SKYLINE"
        )
    if args.collect_now == "weather":
        if args.product not in {"metar", "taf"}:
            parser.error("--collect-now weather requires --product metar or taf")
    elif args.collect_now == "storm":
        if args.product not in {
            "alerts",
            "stations",
            "observations",
            "forecasts",
            "raster",
        }:
            parser.error(
                "--collect-now storm requires --product alerts, stations, "
                "observations, forecasts, or raster"
            )
    elif args.product is not None:
        parser.error("--product is exclusive to --collect-now weather or storm")
    if args.location is not None and not (
        args.collect_now == "storm" and args.product == "forecasts"
    ):
        parser.error("--location requires --collect-now storm --product forecasts")
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    settings = Settings()
    engine = make_engine(settings, pool_size=6, max_overflow=2)
    period = settings.worker_interval_seconds
    adapter = UsgsAdapter(settings.usgs_interval_seconds)
    configured = False
    reference_ready = False

    def poll(force: bool = False) -> Outcome:
        return collect(
            engine,
            adapter,
            timeout=settings.collector_timeout_seconds,
            attempts=settings.collector_max_attempts,
            force=force,
        )

    def poll_skyline(force: bool = False) -> SkylineOutcome:
        nonlocal configured
        if not configured:
            configured = sync_regions(engine, settings.skyline_regions)
            if not configured:
                return "busy"
        return collect_skyline(engine, settings, region_slug=args.region, force=force)

    def ensure_reference() -> bool:
        nonlocal reference_ready
        if reference_ready:
            return True
        reference_ready = ensure_bundled_reference(engine, settings.airports)
        if not reference_ready:
            logger.warning(
                "aviation_reference_unavailable airports=%d", len(settings.airports)
            )
        return reference_ready

    def poll_weather(product: str, force: bool = False):
        if not ensure_reference():
            return "no_airports"
        return collect_aviation_weather(engine, settings, product, force=force)

    storm_configured = False

    def ensure_storm_locations() -> bool:
        nonlocal storm_configured
        if storm_configured:
            return True
        storm_configured = sync_locations(engine, settings.storm_locations)
        if not storm_configured:
            logger.warning("storm_locations_unavailable")
        return storm_configured

    def poll_storm_alerts(force: bool = False):
        return collect_alerts(engine, settings, force=force)

    def poll_storm_stations(force: bool = False):
        return collect_station_metadata(engine, settings, force=force)

    def poll_storm_observations(force: bool = False):
        return collect_observations(engine, settings, force=force)

    def poll_storm_forecasts(force: bool = False, location_slug: str | None = None):
        if not ensure_storm_locations():
            return "busy"
        return collect_forecasts(
            engine, settings, force=force, location_slug=location_slug
        )

    def poll_storm_nowcoast(force: bool = False):
        return collect_nowcoast_raster(engine, settings, force=force)

    def poll_storm_iem(force: bool = False):
        return collect_iem_raster(engine, settings, force=force)

    try:
        if args.collect_now:
            if not settings.allow_manual_collection:
                parser.error("manual collection is disabled for this worker")
            if args.collect_now == "skyline":
                outcome = poll_skyline(force=True)
            elif args.collect_now == "weather":
                outcome = poll_weather(args.product, force=True)
            elif args.collect_now == "storm":
                if not ensure_storm_locations():
                    outcome = "busy"
                elif args.product == "alerts":
                    outcome = poll_storm_alerts(force=True)
                elif args.product == "stations":
                    outcome = poll_storm_stations(force=True)
                elif args.product == "observations":
                    outcome = poll_storm_observations(force=True)
                elif args.product == "forecasts":
                    outcome = poll_storm_forecasts(
                        force=True, location_slug=args.location
                    )
                else:
                    nowcoast = poll_storm_nowcoast(force=True)
                    iem = poll_storm_iem(force=True)
                    outcome = (
                        "collected" if "collected" in {nowcoast, iem} else nowcoast
                    )
            else:
                outcome = poll(force=True)
            logger.info(
                "manual_collection source=%s outcome=%s", args.collect_now, outcome
            )
            return 0 if outcome == "collected" else 1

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
        storm_jobs = {
            "storm-alerts": (
                settings.storm_alert_interval_seconds,
                0.0,
                poll_storm_alerts,
            ),
            "storm-stations": (
                settings.storm_station_metadata_interval_seconds,
                2.0,
                poll_storm_stations,
            ),
            "storm-observations": (
                settings.storm_observation_interval_seconds,
                4.0,
                poll_storm_observations,
            ),
            "storm-forecasts": (
                settings.storm_forecast_interval_seconds,
                6.0,
                poll_storm_forecasts,
            ),
            "storm-nowcoast": (
                settings.storm_raster_interval_seconds,
                8.0,
                poll_storm_nowcoast,
            ),
            "storm-iem": (
                settings.storm_raster_interval_seconds,
                10.0,
                poll_storm_iem,
            ),
        }
        with ThreadPoolExecutor(
            max_workers=8, thread_name_prefix="collector"
        ) as executor:
            pending: Future[Outcome] | None = None
            skyline_pending: Future[SkylineOutcome] | None = None
            weather_pending: dict[str, Future] = {}
            storm_pending: dict[str, Future] = {}
            storm_due: dict[str, float] = {}
            while not stopping.is_set():
                try:
                    if record_heartbeat(engine, period):
                        logger.info("Scheduler heartbeat recorded")
                except SQLAlchemyError as error:
                    logger.warning(
                        "Scheduler heartbeat failed (%s)", type(error).__name__
                    )
                if settings.usgs_enabled and (pending is None or pending.done()):
                    if (
                        pending is not None
                        and (error := pending.exception()) is not None
                    ):
                        logger.error(
                            "collector_run_error source=usgs error_type=%s",
                            type(error).__name__,
                        )
                    pending = executor.submit(poll)
                if skyline_pending is None or skyline_pending.done():
                    if (
                        skyline_pending is not None
                        and (error := skyline_pending.exception()) is not None
                    ):
                        logger.error(
                            "collector_run_error source=adsb.lol error_type=%s",
                            type(error).__name__,
                        )
                    skyline_pending = executor.submit(poll_skyline)
                if settings.aviation_weather_enabled:
                    for product in ("metar", "taf"):
                        current = weather_pending.get(product)
                        if current is not None and not current.done():
                            continue
                        if current is not None and (error := current.exception()):
                            logger.error(
                                "collector_run_error source=aviationweather "
                                "product=%s error_type=%s",
                                product,
                                type(error).__name__,
                            )
                        weather_pending[product] = executor.submit(
                            poll_weather, product
                        )
                if settings.storm_enabled:
                    mono = time.monotonic()
                    for name, (interval, offset, job) in storm_jobs.items():
                        running = storm_pending.get(name)
                        if running is not None and not running.done():
                            continue
                        if (
                            running is not None
                            and (error := running.exception()) is not None
                        ):
                            logger.error(
                                "collector_run_error source=%s error_type=%s",
                                name,
                                type(error).__name__,
                            )
                        due_at = storm_due.get(name)
                        if due_at is None:
                            storm_due[name] = mono + offset
                            continue
                        if mono < due_at:
                            continue
                        storm_pending[name] = executor.submit(job)
                        storm_due[name] = mono + interval
                stopping.wait(5)
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
