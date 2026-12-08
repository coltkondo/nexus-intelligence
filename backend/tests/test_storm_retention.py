from datetime import UTC, datetime

import pytest
import sqlalchemy as sa

from app.config import Settings
from app.storm.collector import prune_storm

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("NEXUS_DB_PASSWORD", "local-test-credential-not-for-production")
    return Settings()


def _database() -> sa.Connection:
    engine = sa.create_engine("sqlite://")
    connection = engine.connect()
    connection.execute(sa.text("ATTACH DATABASE ':memory:' AS nexus"))
    connection.execute(
        sa.text(
            "CREATE TABLE nexus.storm_station_observations "
            "(id INTEGER, observed_at DATETIME)"
        )
    )
    connection.execute(
        sa.text(
            "CREATE TABLE nexus.storm_forecast_runs "
            "(id INTEGER, location_id INTEGER, provider TEXT, product TEXT, "
            "recorded_at DATETIME)"
        )
    )
    connection.execute(
        sa.text(
            "CREATE TABLE nexus.storm_alerts "
            "(id INTEGER, withdrawn_at DATETIME, cancelled_at DATETIME, "
            "ends_at DATETIME, expires_at DATETIME)"
        )
    )
    connection.execute(
        sa.text(
            "CREATE TABLE nexus.storm_raster_frames (id INTEGER, frame_time DATETIME)"
        )
    )
    connection.execute(
        sa.text(
            "CREATE TABLE nexus.storm_provider_requests "
            "(id INTEGER, requested_at DATETIME)"
        )
    )
    return connection


def test_storm_retention_defaults_match_the_operational_budget(settings):
    assert settings.storm_observation_retention_days == 30
    assert settings.storm_forecast_retention_days == 14
    assert settings.storm_alert_retention_days == 180
    assert settings.storm_provider_log_retention_days == 14
    assert settings.storm_raster_retention_hours == 48


def test_prune_storm_removes_only_expired_rows_and_keeps_latest_forecasts(settings):
    with _database() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO nexus.storm_station_observations VALUES "
                "(1, '2026-10-01 00:00:00'), (2, '2026-12-01 00:00:00')"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO nexus.storm_forecast_runs VALUES "
                "(1, 1, 'open_meteo', 'hourly', '2026-12-08 10:00:00'), "
                "(2, 1, 'open_meteo', 'hourly', '2026-10-01 00:00:00'), "
                "(3, 1, 'nws', 'hourly', '2026-10-01 00:00:00'), "
                "(4, 1, 'nws', 'daily', '2026-10-01 00:00:00'), "
                "(5, 1, 'nws', 'daily', '2026-11-01 00:00:00')"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO nexus.storm_alerts VALUES "
                "(1, '2026-01-01 00:00:00', NULL, NULL, NULL), "
                "(2, '2026-09-01 00:00:00', NULL, NULL, NULL), "
                "(3, NULL, NULL, NULL, NULL)"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO nexus.storm_raster_frames VALUES "
                "(1, '2026-12-08 04:00:00'), (2, '2026-12-04 00:00:00')"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO nexus.storm_provider_requests VALUES "
                "(1, '2026-11-01 00:00:00'), (2, '2026-12-01 00:00:00')"
            )
        )

        prune_storm(connection, NOW, settings)

        assert connection.execute(
            sa.text("SELECT id FROM nexus.storm_station_observations ORDER BY id")
        ).scalars().all() == [2]
        assert connection.execute(
            sa.text("SELECT id FROM nexus.storm_forecast_runs ORDER BY id")
        ).scalars().all() == [1, 3, 5]
        assert connection.execute(
            sa.text("SELECT id FROM nexus.storm_alerts ORDER BY id")
        ).scalars().all() == [2, 3]
        assert connection.execute(
            sa.text("SELECT id FROM nexus.storm_raster_frames ORDER BY id")
        ).scalars().all() == [1]
        assert connection.execute(
            sa.text("SELECT id FROM nexus.storm_provider_requests ORDER BY id")
        ).scalars().all() == [2]
