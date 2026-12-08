"""Persistence models for STORM weather intelligence."""

from datetime import datetime

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base

NORMALIZATION_VERSION = 1


class StormStation(Base):
    __tablename__ = "storm_stations"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "station_identifier",
            name="uq_storm_stations_provider_identifier",
        ),
        Index("ix_storm_stations_location", "location", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    station_identifier: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(160))
    timezone: Mapped[str | None] = mapped_column(String(64))
    station_type: Mapped[str | None] = mapped_column(String(32))
    location: Mapped[WKBElement] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False)
    )
    elevation_m: Mapped[float | None] = mapped_column(Float)
    country: Mapped[str | None] = mapped_column(String(2))
    state: Mapped[str | None] = mapped_column(String(8))
    county: Mapped[str | None] = mapped_column(String(96))
    forecast_zone: Mapped[str | None] = mapped_column(String(32))
    county_zone: Mapped[str | None] = mapped_column(String(32))
    fire_weather_zone: Mapped[str | None] = mapped_column(String(32))
    observation_url: Mapped[str | None] = mapped_column(String(512))
    aviation_icao: Mapped[str | None] = mapped_column(String(4))
    source_metadata: Mapped[dict] = mapped_column(JSONB)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default="true")


class StormStationObservation(Base):
    __tablename__ = "storm_station_observations"
    __table_args__ = (
        UniqueConstraint(
            "station_id", "observed_at", name="uq_storm_station_observations"
        ),
        Index(
            "ix_storm_station_observations_station_time",
            "station_id",
            "observed_at",
        ),
        Index("ix_storm_station_observations_observed_at", "observed_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    station_id: Mapped[int] = mapped_column(
        ForeignKey("nexus.storm_stations.id", ondelete="CASCADE")
    )
    provider: Mapped[str] = mapped_column(String(32))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    text_description: Mapped[str | None] = mapped_column(String(256))
    temperature_c: Mapped[float | None] = mapped_column(Float)
    dewpoint_c: Mapped[float | None] = mapped_column(Float)
    relative_humidity_pct: Mapped[float | None] = mapped_column(Float)
    wind_direction_deg: Mapped[float | None] = mapped_column(Float)
    wind_speed_kmh: Mapped[float | None] = mapped_column(Float)
    wind_gust_kmh: Mapped[float | None] = mapped_column(Float)
    barometric_pressure_hpa: Mapped[float | None] = mapped_column(Float)
    sea_level_pressure_hpa: Mapped[float | None] = mapped_column(Float)
    visibility_m: Mapped[float | None] = mapped_column(Float)
    wind_chill_c: Mapped[float | None] = mapped_column(Float)
    heat_index_c: Mapped[float | None] = mapped_column(Float)
    cloud_layers: Mapped[list] = mapped_column(JSONB)
    source_metadata: Mapped[dict] = mapped_column(JSONB)
    normalization_version: Mapped[int] = mapped_column(Integer)


class StormLocation(Base):
    __tablename__ = "storm_locations"
    __table_args__ = (
        Index("ix_storm_locations_location", "location", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(96))
    location: Mapped[WKBElement] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False)
    )
    timezone: Mapped[str] = mapped_column(String(64))
    priority: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default="true")
    origin: Mapped[str] = mapped_column(String(16), server_default="config")
    nws_grid_id: Mapped[str | None] = mapped_column(String(8))
    nws_grid_x: Mapped[int | None] = mapped_column(Integer)
    nws_grid_y: Mapped[int | None] = mapped_column(Integer)
    nws_office: Mapped[str | None] = mapped_column(String(8))
    nws_forecast_url: Mapped[str | None] = mapped_column(String(512))
    nws_hourly_url: Mapped[str | None] = mapped_column(String(512))
    nws_observation_stations_url: Mapped[str | None] = mapped_column(String(512))
    nws_forecast_zone: Mapped[str | None] = mapped_column(String(32))
    nws_county_zone: Mapped[str | None] = mapped_column(String(32))
    nws_fire_weather_zone: Mapped[str | None] = mapped_column(String(32))
    nws_radar_station: Mapped[str | None] = mapped_column(String(8))
    grid_resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(64))
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StormForecastRun(Base):
    __tablename__ = "storm_forecast_runs"
    __table_args__ = (
        UniqueConstraint(
            "location_id",
            "provider",
            "product",
            "recorded_at",
            name="uq_storm_forecast_runs_recorded",
        ),
        Index(
            "ix_storm_forecast_runs_lookup",
            "location_id",
            "provider",
            "product",
            "recorded_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    location_id: Mapped[int] = mapped_column(
        ForeignKey("nexus.storm_locations.id", ondelete="CASCADE")
    )
    provider: Mapped[str] = mapped_column(String(32))
    product: Mapped[str] = mapped_column(String(16))
    model: Mapped[str | None] = mapped_column(String(64))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str] = mapped_column(String(64))
    source_metadata: Mapped[dict] = mapped_column(JSONB)
    normalization_version: Mapped[int] = mapped_column(Integer)


class StormForecastValue(Base):
    __tablename__ = "storm_forecast_values"
    __table_args__ = (
        UniqueConstraint("run_id", "valid_at", name="uq_storm_forecast_values"),
        Index("ix_storm_forecast_values_run", "run_id", "valid_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("nexus.storm_forecast_runs.id", ondelete="CASCADE")
    )
    valid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_daytime: Mapped[bool | None] = mapped_column(Boolean)
    temperature_c: Mapped[float | None] = mapped_column(Float)
    temperature_min_c: Mapped[float | None] = mapped_column(Float)
    temperature_max_c: Mapped[float | None] = mapped_column(Float)
    apparent_temperature_c: Mapped[float | None] = mapped_column(Float)
    relative_humidity_pct: Mapped[float | None] = mapped_column(Float)
    dewpoint_c: Mapped[float | None] = mapped_column(Float)
    precipitation_mm: Mapped[float | None] = mapped_column(Float)
    precipitation_probability_pct: Mapped[float | None] = mapped_column(Float)
    wind_speed_kmh: Mapped[float | None] = mapped_column(Float)
    wind_direction_deg: Mapped[float | None] = mapped_column(Float)
    wind_gust_kmh: Mapped[float | None] = mapped_column(Float)
    pressure_msl_hpa: Mapped[float | None] = mapped_column(Float)
    surface_pressure_hpa: Mapped[float | None] = mapped_column(Float)
    cloud_cover_pct: Mapped[float | None] = mapped_column(Float)
    visibility_m: Mapped[float | None] = mapped_column(Float)
    weather_code: Mapped[int | None] = mapped_column(Integer)
    short_forecast: Mapped[str | None] = mapped_column(Text)
    source_metadata: Mapped[dict] = mapped_column(JSONB)


class StormAlert(Base):
    __tablename__ = "storm_alerts"
    __table_args__ = (
        UniqueConstraint(
            "provider", "provider_alert_id", name="uq_storm_alerts_provider_alert"
        ),
        Index("ix_storm_alerts_scope", "scope"),
        Index("ix_storm_alerts_sent", "sent_at", "id"),
        Index("ix_storm_alerts_expires", "expires_at"),
        Index("ix_storm_alerts_display", "display_priority", "sent_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    provider_alert_id: Mapped[str] = mapped_column(String(256))
    event: Mapped[str] = mapped_column(String(160))
    headline: Mapped[str | None] = mapped_column(String(512))
    description: Mapped[str | None] = mapped_column(Text)
    instruction: Mapped[str | None] = mapped_column(Text)
    area_desc: Mapped[str | None] = mapped_column(String(1024))
    severity: Mapped[str | None] = mapped_column(String(24))
    certainty: Mapped[str | None] = mapped_column(String(24))
    urgency: Mapped[str | None] = mapped_column(String(24))
    status: Mapped[str | None] = mapped_column(String(24))
    message_type: Mapped[str | None] = mapped_column(String(24))
    category: Mapped[str | None] = mapped_column(String(32))
    response: Mapped[str | None] = mapped_column(String(32))
    sender_name: Mapped[str | None] = mapped_column(String(160))
    issuing_office: Mapped[str | None] = mapped_column(String(160))
    scope: Mapped[str] = mapped_column(String(64))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    onset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    zones: Mapped[list] = mapped_column(JSONB)
    references: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    source_url: Mapped[str | None] = mapped_column(String(1024))
    display_priority: Mapped[int] = mapped_column(Integer, server_default="0")
    content_hash: Mapped[str | None] = mapped_column(String(64))
    parameters: Mapped[dict] = mapped_column(JSONB)
    source_metadata: Mapped[dict] = mapped_column(JSONB)
    normalization_version: Mapped[int] = mapped_column(Integer)


class StormAlertGeometry(Base):
    __tablename__ = "storm_alert_geometries"
    __table_args__ = (
        UniqueConstraint("alert_id", "source", name="uq_storm_alert_geometries_source"),
        Index(
            "ix_storm_alert_geometries_geometry",
            "geometry",
            postgresql_using="gist",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    alert_id: Mapped[int] = mapped_column(
        ForeignKey("nexus.storm_alerts.id", ondelete="CASCADE")
    )
    source: Mapped[str] = mapped_column(String(16))
    quality: Mapped[str] = mapped_column(String(24), server_default="direct")
    zone_ids: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    resolved_zone_ids: Mapped[list] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    geometry: Mapped[WKBElement] = mapped_column(
        Geometry("MULTIPOLYGON", srid=4326, spatial_index=False)
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StormAlertVersion(Base):
    __tablename__ = "storm_alert_versions"
    __table_args__ = (
        UniqueConstraint(
            "alert_id", "content_hash", name="uq_storm_alert_versions_hash"
        ),
        Index("ix_storm_alert_versions_alert", "alert_id", "received_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    alert_id: Mapped[int] = mapped_column(
        ForeignKey("nexus.storm_alerts.id", ondelete="CASCADE")
    )
    content_hash: Mapped[str] = mapped_column(String(64))
    event: Mapped[str] = mapped_column(String(160))
    headline: Mapped[str | None] = mapped_column(String(512))
    severity: Mapped[str | None] = mapped_column(String(24))
    status: Mapped[str | None] = mapped_column(String(24))
    message_type: Mapped[str | None] = mapped_column(String(24))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_url: Mapped[str | None] = mapped_column(String(1024))
    geometry_quality: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict] = mapped_column(JSONB)


class StormZone(Base):
    __tablename__ = "storm_zones"
    __table_args__ = (
        UniqueConstraint("provider", "zone_id", name="uq_storm_zones_provider_id"),
        Index("ix_storm_zones_geometry", "geometry", postgresql_using="gist"),
        Index("ix_storm_zones_type", "zone_type", "zone_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    zone_id: Mapped[str] = mapped_column(String(32))
    zone_type: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(160))
    state: Mapped[str | None] = mapped_column(String(8))
    geometry: Mapped[WKBElement] = mapped_column(
        Geometry("MULTIPOLYGON", srid=4326, spatial_index=False)
    )
    source_url: Mapped[str] = mapped_column(String(1024))
    source_metadata: Mapped[dict] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StormRasterProduct(Base):
    __tablename__ = "storm_raster_products"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    product: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    crs: Mapped[str] = mapped_column(String(32))
    image_format: Mapped[str] = mapped_column(String(32))
    temporal_support: Mapped[str] = mapped_column(String(24))
    attribution: Mapped[str] = mapped_column(String(256))
    license_name: Mapped[str | None] = mapped_column(String(96))
    license_url: Mapped[str | None] = mapped_column(String(512))
    homepage: Mapped[str | None] = mapped_column(String(512))
    coverage_min_lon: Mapped[float | None] = mapped_column(Float)
    coverage_min_lat: Mapped[float | None] = mapped_column(Float)
    coverage_max_lon: Mapped[float | None] = mapped_column(Float)
    coverage_max_lat: Mapped[float | None] = mapped_column(Float)
    url_template: Mapped[str] = mapped_column(String(1024))
    source_metadata: Mapped[dict] = mapped_column(JSONB)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default="true")


class StormRasterFrame(Base):
    __tablename__ = "storm_raster_frames"
    __table_args__ = (
        ForeignKeyConstraint(
            ["provider", "product"],
            [
                "nexus.storm_raster_products.provider",
                "nexus.storm_raster_products.product",
            ],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "provider", "product", "frame_time", name="uq_storm_raster_frames"
        ),
        Index(
            "ix_storm_raster_frames_lookup",
            "provider",
            "product",
            "frame_time",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    product: Mapped[str] = mapped_column(String(64))
    frame_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    frame_time_source: Mapped[str] = mapped_column(String(16))
    crs: Mapped[str] = mapped_column(String(32))
    image_format: Mapped[str] = mapped_column(String(32))
    url: Mapped[str] = mapped_column(String(1024))
    coverage_min_lon: Mapped[float | None] = mapped_column(Float)
    coverage_min_lat: Mapped[float | None] = mapped_column(Float)
    coverage_max_lon: Mapped[float | None] = mapped_column(Float)
    coverage_max_lat: Mapped[float | None] = mapped_column(Float)
    attribution: Mapped[str] = mapped_column(String(256))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_metadata: Mapped[dict] = mapped_column(JSONB)


class StormProviderHealth(Base):
    __tablename__ = "storm_provider_health"
    __table_args__ = (Index("ix_storm_provider_health_provider", "provider"),)

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    product: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(64))
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default="0")
    total_failures: Mapped[int] = mapped_column(Integer, server_default="0")
    last_record_count: Mapped[int | None] = mapped_column(Integer)
    last_invalid_count: Mapped[int | None] = mapped_column(Integer)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cache_etag: Mapped[str | None] = mapped_column(String(256))
    cache_last_modified: Mapped[str | None] = mapped_column(String(64))
    cache_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_not_modified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    last_pruned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scope: Mapped[str | None] = mapped_column(String(128))
    last_duration_ms: Mapped[int | None] = mapped_column(Integer)


class StormProviderRequest(Base):
    __tablename__ = "storm_provider_requests"
    __table_args__ = (
        Index(
            "ix_storm_provider_requests_provider_time",
            "provider",
            "requested_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    product: Mapped[str] = mapped_column(String(32))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


__all__ = [
    "Base",
    "NORMALIZATION_VERSION",
    "StormAlert",
    "StormAlertGeometry",
    "StormAlertVersion",
    "StormForecastRun",
    "StormForecastValue",
    "StormLocation",
    "StormProviderHealth",
    "StormProviderRequest",
    "StormRasterFrame",
    "StormRasterProduct",
    "StormStation",
    "StormStationObservation",
    "StormZone",
    "text",
]
