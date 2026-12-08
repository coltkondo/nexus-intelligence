"""PostgreSQL-backed STORM regressions.

The required deterministic suite exercises these paths against an isolated
PostgreSQL/PostGIS database. They are skipped unless NEXUS_TEST_DATABASE_URL is
set, so the ordinary unit suite never writes to a developer's database.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, delete, insert
from sqlalchemy.orm import Session

from app.storm.api import RasterFilters, radar_frames
from app.storm.models import StormRasterFrame, StormRasterProduct

URL = os.environ.get("NEXUS_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not URL, reason="NEXUS_TEST_DATABASE_URL is required for PostgreSQL regression"
)


def settings() -> SimpleNamespace:
    return SimpleNamespace(
        storm_alert_interval_seconds=180,
        storm_observation_interval_seconds=600,
        storm_forecast_interval_seconds=1800,
        storm_station_metadata_interval_seconds=86400,
        storm_raster_interval_seconds=300,
    )


def test_radar_limit_is_per_product_and_reports_truncation():
    engine = create_engine(URL, future=True)
    now = datetime.now(UTC)
    products = [
        ("test_iem_a", "inside", -78.0, 38.0, -76.0, 40.0),
        ("test_iem_b", "outside", -100.0, 30.0, -90.0, 40.0),
    ]
    try:
        with Session(engine) as session, session.begin():
            for product, title, west, south, east, north in products:
                session.execute(
                    insert(StormRasterProduct).values(
                        provider="iem",
                        product=product,
                        title=title,
                        description=None,
                        crs="EPSG:3857",
                        image_format="image/png",
                        temporal_support="provider",
                        attribution="test",
                        license_name=None,
                        license_url=None,
                        homepage=None,
                        coverage_min_lon=west,
                        coverage_min_lat=south,
                        coverage_max_lon=east,
                        coverage_max_lat=north,
                        url_template="https://mesonet.agron.iastate.edu/{z}/{x}/{y}.png",
                        source_metadata={},
                        first_seen_at=now,
                        last_seen_at=now,
                        enabled=True,
                    )
                )
                for index in range(4):
                    session.execute(
                        insert(StormRasterFrame).values(
                            provider="iem",
                            product=product,
                            frame_time=now - timedelta(minutes=index * 5),
                            frame_time_source="provider",
                            crs="EPSG:3857",
                            image_format="image/png",
                            url=f"https://mesonet.agron.iastate.edu/{product}/{index}.png",
                            coverage_min_lon=west,
                            coverage_min_lat=south,
                            coverage_max_lon=east,
                            coverage_max_lat=north,
                            attribution="test",
                            retrieved_at=now,
                            first_seen_at=now,
                            last_seen_at=now,
                            source_metadata={},
                        )
                    )
        filters = RasterFilters(
            provider="iem",
            hours=24,
            limit=2,
            bbox="-77.5,38.5,-76.5,39.5",
        )
        request = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(settings=settings()))
        )
        with engine.connect() as connection:
            payload = radar_frames(filters, connection, request)
        assert payload.truncated is True
        assert len(payload.frames) == 2
        assert {frame.product for frame in payload.frames} == {"test_iem_a"}
        assert {frame.product for frame in payload.frames} <= {
            "test_iem_a",
            "test_iem_b",
        }
        product = next(
            item for item in payload.products if item.product == "test_iem_a"
        )
        assert product.frame_count == 4
        assert product.newest_frame_at is not None
    finally:
        with Session(engine) as session, session.begin():
            session.execute(
                delete(StormRasterFrame).where(
                    StormRasterFrame.product.in_(["test_iem_a", "test_iem_b"])
                )
            )
            session.execute(
                delete(StormRasterProduct).where(
                    StormRasterProduct.product.in_(["test_iem_a", "test_iem_b"])
                )
            )
        engine.dispose()
