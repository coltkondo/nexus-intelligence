"""Add airport reference, aviation weather and airport traffic intelligence."""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0005_airport_intelligence"
down_revision = "0004_skyline_history"
branch_labels = None
depends_on = None

SCHEMA = "nexus"


def upgrade() -> None:
    op.create_table(
        "airport_datasets",
        sa.Column("source", sa.String(32), primary_key=True),
        sa.Column("source_url", sa.String(255), nullable=False),
        sa.Column("dictionary_url", sa.String(255)),
        sa.Column("license", sa.String(64), nullable=False),
        sa.Column("version", sa.String(96), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("airports_sha256", sa.String(64)),
        sa.Column("runways_sha256", sa.String(64)),
        sa.Column("airport_count", sa.Integer(), nullable=False),
        sa.Column("runway_count", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        schema=SCHEMA,
    )
    op.create_table(
        "airports",
        sa.Column("icao", sa.String(4), primary_key=True),
        sa.Column("iata", sa.String(3)),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("municipality", sa.String(96)),
        sa.Column("iso_country", sa.String(2), nullable=False),
        sa.Column("country", sa.String(96), nullable=False),
        sa.Column("iso_region", sa.String(16)),
        sa.Column(
            "location",
            Geometry("POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("elevation_m", sa.Float()),
        sa.Column("airport_type", sa.String(32), nullable=False),
        sa.Column("timezone", sa.String(64)),
        sa.Column("scheduled_service", sa.Boolean(), nullable=False),
        sa.Column("home_link", sa.String(255)),
        sa.Column("wikipedia_link", sa.String(255)),
        sa.Column("source_name", sa.String(32), nullable=False),
        sa.Column("source_id", sa.String(32), nullable=False),
        sa.Column("dataset_version", sa.String(96), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.UniqueConstraint("source_name", "source_id", name="uq_airports_source_id"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_nexus_airports_location",
        "airports",
        ["location"],
        schema=SCHEMA,
        postgresql_using="gist",
    )
    op.create_table(
        "airport_runways",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "airport_icao",
            sa.String(4),
            sa.ForeignKey(f"{SCHEMA}.airports.icao", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_id", sa.String(32), nullable=False),
        sa.Column("designation", sa.String(12), nullable=False),
        sa.Column("length_m", sa.Float()),
        sa.Column("width_m", sa.Float()),
        sa.Column("surface", sa.String(32)),
        sa.Column("lighted", sa.Boolean(), nullable=False),
        sa.Column("closed", sa.Boolean(), nullable=False),
        sa.Column("le_ident", sa.String(8)),
        sa.Column("le_latitude", sa.Float()),
        sa.Column("le_longitude", sa.Float()),
        sa.Column("le_elevation_m", sa.Float()),
        sa.Column("le_heading_true_deg", sa.Float()),
        sa.Column("le_displaced_threshold_m", sa.Float()),
        sa.Column("he_ident", sa.String(8)),
        sa.Column("he_latitude", sa.Float()),
        sa.Column("he_longitude", sa.Float()),
        sa.Column("he_elevation_m", sa.Float()),
        sa.Column("he_heading_true_deg", sa.Float()),
        sa.Column("he_displaced_threshold_m", sa.Float()),
        sa.Column("source_name", sa.String(32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "airport_icao",
            "source_id",
            name="uq_airport_runways_source_id",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_nexus_airport_runways_airport",
        "airport_runways",
        ["airport_icao"],
        schema=SCHEMA,
    )
    op.create_table(
        "aviation_weather_observations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "icao",
            sa.String(4),
            sa.ForeignKey(f"{SCHEMA}.airports.icao"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("report_type", sa.String(8), nullable=False),
        sa.Column("observation_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("report_time", sa.DateTime(timezone=True)),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("is_correction", sa.Boolean(), nullable=False),
        sa.Column("wind_direction_deg", sa.Integer()),
        sa.Column("wind_speed_kt", sa.Float()),
        sa.Column("wind_gust_kt", sa.Float()),
        sa.Column("wind_variable_from_deg", sa.Integer()),
        sa.Column("wind_variable_to_deg", sa.Integer()),
        sa.Column("visibility_sm", sa.Float()),
        sa.Column("visibility_qualifier", sa.String(12)),
        sa.Column("temperature_c", sa.Float()),
        sa.Column("dewpoint_c", sa.Float()),
        sa.Column("altimeter_hpa", sa.Float()),
        sa.Column("sea_level_pressure_hpa", sa.Float()),
        sa.Column("cloud_layers", postgresql.JSONB(), nullable=False),
        sa.Column("ceiling_ft_agl", sa.Integer()),
        sa.Column("vertical_visibility_ft", sa.Integer()),
        sa.Column("weather_phenomena", sa.String(64)),
        sa.Column("flight_category", sa.String(8)),
        sa.Column("flight_category_source", sa.String(12)),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False),
        sa.Column("normalization_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "icao",
            "observation_time",
            "report_type",
            name="uq_aviation_weather_observation",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_nexus_aviation_weather_icao_time",
        "aviation_weather_observations",
        ["icao", "observation_time"],
        schema=SCHEMA,
    )
    op.create_table(
        "aviation_tafs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "icao",
            sa.String(4),
            sa.ForeignKey(f"{SCHEMA}.airports.icao"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("is_amendment", sa.Boolean(), nullable=False),
        sa.Column("is_correction", sa.Boolean(), nullable=False),
        sa.Column("is_cancelled", sa.Boolean(), nullable=False),
        sa.Column("periods", postgresql.JSONB(), nullable=False),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False),
        sa.Column("normalization_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("icao", "issued_at", name="uq_aviation_taf_issue"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_nexus_aviation_tafs_icao_issued",
        "aviation_tafs",
        ["icao", "issued_at"],
        schema=SCHEMA,
    )
    op.create_table(
        "aviation_weather_state",
        sa.Column("product", sa.String(16), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("last_valid_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(64)),
        sa.Column(
            "consecutive_failures", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column("last_station_count", sa.Integer()),
        sa.Column(
            "last_missing_stations",
            postgresql.JSONB(),
            nullable=False,
        ),
        sa.Column("cooldown_until", sa.DateTime(timezone=True)),
        sa.Column("last_pruned_at", sa.DateTime(timezone=True)),
        schema=SCHEMA,
    )
    op.create_table(
        "aviation_weather_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("product", sa.String(16), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_nexus_aviation_weather_requests_time",
        "aviation_weather_requests",
        ["provider", "product", "requested_at"],
        schema=SCHEMA,
    )
    # Airport proximity queries compare geographies. The expression index keeps
    # geodesic distance filters indexed on the existing position archive.
    op.execute(
        "CREATE INDEX ix_nexus_skyline_positions_geography "
        "ON nexus.skyline_positions USING gist ((location::geography))"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nexus.airport_datasets, nexus.airports, "
        "nexus.airport_runways, nexus.aviation_weather_state TO nexus_app"
    )
    op.execute("GRANT DELETE ON nexus.airport_runways TO nexus_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "nexus.aviation_weather_observations, nexus.aviation_tafs TO nexus_app"
    )
    op.execute(
        "GRANT SELECT, INSERT, DELETE ON nexus.aviation_weather_requests TO nexus_app"
    )
    op.execute(
        "GRANT USAGE ON SEQUENCE nexus.airport_runways_id_seq, "
        "nexus.aviation_weather_observations_id_seq, "
        "nexus.aviation_tafs_id_seq, "
        "nexus.aviation_weather_requests_id_seq TO nexus_app"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS nexus.ix_nexus_skyline_positions_geography")
    for table in (
        "aviation_weather_requests",
        "aviation_weather_state",
        "aviation_tafs",
        "aviation_weather_observations",
        "airport_runways",
        "airports",
        "airport_datasets",
    ):
        op.drop_table(table, schema=SCHEMA)
