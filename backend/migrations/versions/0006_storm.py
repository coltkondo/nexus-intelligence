"""Add STORM weather stations, forecasts, alerts and raster metadata."""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0006_storm"
down_revision = "0005_airport_intelligence"
branch_labels = None
depends_on = None

SCHEMA = "nexus"


def upgrade() -> None:
    op.create_table(
        "storm_stations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("station_identifier", sa.String(16), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("timezone", sa.String(64)),
        sa.Column("station_type", sa.String(32)),
        sa.Column(
            "location",
            Geometry("POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("elevation_m", sa.Float()),
        sa.Column("country", sa.String(2)),
        sa.Column("state", sa.String(8)),
        sa.Column("county", sa.String(96)),
        sa.Column("forecast_zone", sa.String(32)),
        sa.Column("county_zone", sa.String(32)),
        sa.Column("fire_weather_zone", sa.String(32)),
        sa.Column("observation_url", sa.String(512)),
        sa.Column("aviation_icao", sa.String(4)),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.UniqueConstraint(
            "provider",
            "station_identifier",
            name="uq_storm_stations_provider_identifier",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_stations_location",
        "storm_stations",
        ["location"],
        schema=SCHEMA,
        postgresql_using="gist",
    )
    op.create_table(
        "storm_station_observations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "station_id",
            sa.BigInteger(),
            sa.ForeignKey(f"{SCHEMA}.storm_stations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("text_description", sa.String(256)),
        sa.Column("temperature_c", sa.Float()),
        sa.Column("dewpoint_c", sa.Float()),
        sa.Column("relative_humidity_pct", sa.Float()),
        sa.Column("wind_direction_deg", sa.Float()),
        sa.Column("wind_speed_kmh", sa.Float()),
        sa.Column("wind_gust_kmh", sa.Float()),
        sa.Column("barometric_pressure_hpa", sa.Float()),
        sa.Column("sea_level_pressure_hpa", sa.Float()),
        sa.Column("visibility_m", sa.Float()),
        sa.Column("wind_chill_c", sa.Float()),
        sa.Column("heat_index_c", sa.Float()),
        sa.Column("cloud_layers", postgresql.JSONB(), nullable=False),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False),
        sa.Column("normalization_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "station_id",
            "observed_at",
            name="uq_storm_station_observations",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_station_observations_station_time",
        "storm_station_observations",
        ["station_id", "observed_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_station_observations_observed_at",
        "storm_station_observations",
        ["observed_at"],
        schema=SCHEMA,
    )
    op.create_table(
        "storm_locations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("slug", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(96), nullable=False),
        sa.Column(
            "location",
            Geometry("POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("nws_grid_id", sa.String(8)),
        sa.Column("nws_grid_x", sa.Integer()),
        sa.Column("nws_grid_y", sa.Integer()),
        sa.Column("nws_office", sa.String(8)),
        sa.Column("nws_forecast_url", sa.String(512)),
        sa.Column("nws_hourly_url", sa.String(512)),
        sa.Column("nws_observation_stations_url", sa.String(512)),
        sa.Column("nws_forecast_zone", sa.String(32)),
        sa.Column("nws_county_zone", sa.String(32)),
        sa.Column("nws_fire_weather_zone", sa.String(32)),
        sa.Column("nws_radar_station", sa.String(8)),
        sa.Column("grid_resolved_at", sa.DateTime(timezone=True)),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(64)),
        sa.Column(
            "consecutive_failures", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_locations_location",
        "storm_locations",
        ["location"],
        schema=SCHEMA,
        postgresql_using="gist",
    )
    op.create_table(
        "storm_forecast_runs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "location_id",
            sa.BigInteger(),
            sa.ForeignKey(f"{SCHEMA}.storm_locations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("product", sa.String(16), nullable=False),
        sa.Column("model", sa.String(64)),
        sa.Column("issued_at", sa.DateTime(timezone=True)),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False),
        sa.Column("normalization_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "location_id",
            "provider",
            "product",
            "recorded_at",
            name="uq_storm_forecast_runs_recorded",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_forecast_runs_lookup",
        "storm_forecast_runs",
        ["location_id", "provider", "product", "recorded_at"],
        schema=SCHEMA,
    )
    op.create_table(
        "storm_forecast_values",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "run_id",
            sa.BigInteger(),
            sa.ForeignKey(f"{SCHEMA}.storm_forecast_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("valid_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True)),
        sa.Column("is_daytime", sa.Boolean()),
        sa.Column("temperature_c", sa.Float()),
        sa.Column("temperature_min_c", sa.Float()),
        sa.Column("temperature_max_c", sa.Float()),
        sa.Column("apparent_temperature_c", sa.Float()),
        sa.Column("relative_humidity_pct", sa.Float()),
        sa.Column("dewpoint_c", sa.Float()),
        sa.Column("precipitation_mm", sa.Float()),
        sa.Column("precipitation_probability_pct", sa.Float()),
        sa.Column("wind_speed_kmh", sa.Float()),
        sa.Column("wind_direction_deg", sa.Float()),
        sa.Column("wind_gust_kmh", sa.Float()),
        sa.Column("pressure_msl_hpa", sa.Float()),
        sa.Column("surface_pressure_hpa", sa.Float()),
        sa.Column("cloud_cover_pct", sa.Float()),
        sa.Column("visibility_m", sa.Float()),
        sa.Column("weather_code", sa.Integer()),
        sa.Column("short_forecast", sa.Text()),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint("run_id", "valid_at", name="uq_storm_forecast_values"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_forecast_values_run",
        "storm_forecast_values",
        ["run_id", "valid_at"],
        schema=SCHEMA,
    )
    op.create_table(
        "storm_alerts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("provider_alert_id", sa.String(256), nullable=False),
        sa.Column("event", sa.String(160), nullable=False),
        sa.Column("headline", sa.String(512)),
        sa.Column("description", sa.Text()),
        sa.Column("instruction", sa.Text()),
        sa.Column("area_desc", sa.String(1024)),
        sa.Column("severity", sa.String(24)),
        sa.Column("certainty", sa.String(24)),
        sa.Column("urgency", sa.String(24)),
        sa.Column("status", sa.String(24)),
        sa.Column("message_type", sa.String(24)),
        sa.Column("category", sa.String(32)),
        sa.Column("response", sa.String(32)),
        sa.Column("sender_name", sa.String(160)),
        sa.Column("scope", sa.String(64), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("effective_at", sa.DateTime(timezone=True)),
        sa.Column("onset_at", sa.DateTime(timezone=True)),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("zones", postgresql.JSONB(), nullable=False),
        sa.Column("parameters", postgresql.JSONB(), nullable=False),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False),
        sa.Column("normalization_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "provider",
            "provider_alert_id",
            name="uq_storm_alerts_provider_alert",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_storm_alerts_scope", "storm_alerts", ["scope"], schema=SCHEMA)
    op.create_index(
        "ix_storm_alerts_sent", "storm_alerts", ["sent_at", "id"], schema=SCHEMA
    )
    op.create_index(
        "ix_storm_alerts_expires", "storm_alerts", ["expires_at"], schema=SCHEMA
    )
    op.create_table(
        "storm_alert_geometries",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "alert_id",
            sa.BigInteger(),
            sa.ForeignKey(f"{SCHEMA}.storm_alerts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column(
            "geometry",
            Geometry("MULTIPOLYGON", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "alert_id", "source", name="uq_storm_alert_geometries_source"
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_alert_geometries_geometry",
        "storm_alert_geometries",
        ["geometry"],
        schema=SCHEMA,
        postgresql_using="gist",
    )
    op.create_table(
        "storm_raster_products",
        sa.Column("provider", sa.String(32), primary_key=True),
        sa.Column("product", sa.String(64), primary_key=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("crs", sa.String(32), nullable=False),
        sa.Column("image_format", sa.String(32), nullable=False),
        sa.Column("temporal_support", sa.String(24), nullable=False),
        sa.Column("attribution", sa.String(256), nullable=False),
        sa.Column("license_name", sa.String(96)),
        sa.Column("license_url", sa.String(512)),
        sa.Column("homepage", sa.String(512)),
        sa.Column("coverage_min_lon", sa.Float()),
        sa.Column("coverage_min_lat", sa.Float()),
        sa.Column("coverage_max_lon", sa.Float()),
        sa.Column("coverage_max_lat", sa.Float()),
        sa.Column("url_template", sa.String(1024), nullable=False),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="true", nullable=False),
        schema=SCHEMA,
    )
    op.create_table(
        "storm_raster_frames",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("product", sa.String(64), nullable=False),
        sa.Column("frame_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("frame_time_source", sa.String(16), nullable=False),
        sa.Column("crs", sa.String(32), nullable=False),
        sa.Column("image_format", sa.String(32), nullable=False),
        sa.Column("url", sa.String(1024), nullable=False),
        sa.Column("coverage_min_lon", sa.Float()),
        sa.Column("coverage_min_lat", sa.Float()),
        sa.Column("coverage_max_lon", sa.Float()),
        sa.Column("coverage_max_lat", sa.Float()),
        sa.Column("attribution", sa.String(256), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["provider", "product"],
            [
                f"{SCHEMA}.storm_raster_products.provider",
                f"{SCHEMA}.storm_raster_products.product",
            ],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "provider", "product", "frame_time", name="uq_storm_raster_frames"
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_raster_frames_lookup",
        "storm_raster_frames",
        ["provider", "product", "frame_time"],
        schema=SCHEMA,
    )
    op.create_table(
        "storm_provider_health",
        sa.Column("provider", sa.String(32), primary_key=True),
        sa.Column("product", sa.String(32), primary_key=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(64)),
        sa.Column(
            "consecutive_failures", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column("total_failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_record_count", sa.Integer()),
        sa.Column("last_invalid_count", sa.Integer()),
        sa.Column("cooldown_until", sa.DateTime(timezone=True)),
        sa.Column("cache_etag", sa.String(256)),
        sa.Column("cache_last_modified", sa.String(64)),
        sa.Column("cache_expires_at", sa.DateTime(timezone=True)),
        sa.Column("last_not_modified_at", sa.DateTime(timezone=True)),
        sa.Column("last_pruned_at", sa.DateTime(timezone=True)),
        sa.Column("scope", sa.String(128)),
        sa.Column("last_duration_ms", sa.Integer()),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_provider_health_provider",
        "storm_provider_health",
        ["provider"],
        schema=SCHEMA,
    )
    op.create_table(
        "storm_provider_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("product", sa.String(32), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_provider_requests_provider_time",
        "storm_provider_requests",
        ["provider", "requested_at"],
        schema=SCHEMA,
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nexus.storm_stations, "
        "nexus.storm_locations, nexus.storm_provider_health TO nexus_app"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "nexus.storm_station_observations, nexus.storm_forecast_runs, "
        "nexus.storm_forecast_values, nexus.storm_alert_geometries, "
        "nexus.storm_raster_frames TO nexus_app"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON nexus.storm_alerts, "
        "nexus.storm_raster_products TO nexus_app"
    )
    op.execute(
        "GRANT SELECT, INSERT, DELETE ON nexus.storm_provider_requests TO nexus_app"
    )
    op.execute(
        "GRANT USAGE ON SEQUENCE nexus.storm_stations_id_seq, "
        "nexus.storm_station_observations_id_seq, nexus.storm_locations_id_seq, "
        "nexus.storm_forecast_runs_id_seq, nexus.storm_forecast_values_id_seq, "
        "nexus.storm_alerts_id_seq, nexus.storm_alert_geometries_id_seq, "
        "nexus.storm_raster_frames_id_seq, nexus.storm_provider_requests_id_seq "
        "TO nexus_app"
    )


def downgrade() -> None:
    for table in (
        "storm_provider_requests",
        "storm_provider_health",
        "storm_raster_frames",
        "storm_raster_products",
        "storm_alert_geometries",
        "storm_alerts",
        "storm_forecast_values",
        "storm_forecast_runs",
        "storm_locations",
        "storm_station_observations",
        "storm_stations",
    ):
        op.drop_table(table, schema=SCHEMA)
