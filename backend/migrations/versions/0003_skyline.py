"""Add the SKYLINE aircraft archive, regional snapshots and quota ledger."""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry

revision = "0003_skyline"
down_revision = "0002_earthquakes"
branch_labels = None
depends_on = None

SCHEMA = "nexus"


def upgrade() -> None:
    op.create_table(
        "skyline_regions",
        sa.Column("slug", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(96), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("radius_nm", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("source_generated_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(64)),
        sa.Column(
            "consecutive_failures", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column("last_invalid_count", sa.Integer()),
        schema=SCHEMA,
    )
    op.create_table(
        "skyline_aircraft",
        sa.Column("identifier", sa.String(7), primary_key=True),
        sa.Column("first_collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_collected_at", sa.DateTime(timezone=True), nullable=False),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_nexus_skyline_aircraft_last_collected_at",
        "skyline_aircraft",
        ["last_collected_at"],
        schema=SCHEMA,
    )
    op.create_table(
        "skyline_positions",
        sa.Column(
            "identifier",
            sa.String(7),
            sa.ForeignKey("nexus.skyline_aircraft.identifier"),
            primary_key=True,
        ),
        sa.Column("observed_at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "location",
            Geometry("POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("callsign", sa.String(32)),
        sa.Column("aircraft_type", sa.String(12)),
        sa.Column("position_source", sa.String(32)),
        sa.Column("barometric_altitude_m", sa.Float()),
        sa.Column("geometric_altitude_m", sa.Float()),
        sa.Column("ground_speed_mps", sa.Float()),
        sa.Column("ground_track_deg", sa.Float()),
        sa.Column("vertical_rate_mps", sa.Float()),
        sa.Column("vertical_rate_source", sa.String(10)),
        sa.Column("on_ground", sa.Boolean()),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_nexus_skyline_positions_observed_at",
        "skyline_positions",
        ["observed_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_skyline_positions_location",
        "skyline_positions",
        ["location"],
        schema=SCHEMA,
        postgresql_using="gist",
    )
    op.create_table(
        "skyline_latest",
        sa.Column(
            "region_slug",
            sa.String(32),
            sa.ForeignKey("nexus.skyline_regions.slug"),
            primary_key=True,
        ),
        sa.Column("identifier", sa.String(7), primary_key=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["identifier", "observed_at"],
            [
                "nexus.skyline_positions.identifier",
                "nexus.skyline_positions.observed_at",
            ],
            ondelete="CASCADE",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_skyline_latest_position",
        "skyline_latest",
        ["identifier", "observed_at"],
        schema=SCHEMA,
    )
    op.create_table(
        "skyline_provider_state",
        sa.Column("provider", sa.String(32), primary_key=True),
        sa.Column("cooldown_until", sa.DateTime(timezone=True)),
        sa.Column("last_pruned_at", sa.DateTime(timezone=True)),
        schema=SCHEMA,
    )
    op.create_table(
        "skyline_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "provider",
            sa.String(32),
            sa.ForeignKey("nexus.skyline_provider_state.provider"),
            nullable=False,
        ),
        sa.Column(
            "region_slug",
            sa.String(32),
            sa.ForeignKey("nexus.skyline_regions.slug"),
            nullable=False,
        ),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_skyline_requests_provider_time",
        "skyline_requests",
        ["provider", "requested_at"],
        schema=SCHEMA,
    )
    op.execute("""INSERT INTO nexus.skyline_regions (slug, name, latitude, longitude, radius_nm, enabled) VALUES
        ('washington-dc', 'Washington metropolitan area', 38.9072, -77.0369, 45, true),
        ('atlanta', 'Atlanta metropolitan area', 33.7490, -84.3880, 40, true)""")
    op.execute(
        "INSERT INTO nexus.skyline_provider_state (provider) VALUES ('adsb.lol')"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nexus.skyline_regions, nexus.skyline_provider_state TO nexus_app"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON nexus.skyline_aircraft TO nexus_app"
    )
    op.execute(
        "GRANT SELECT, INSERT, DELETE ON nexus.skyline_positions, nexus.skyline_latest, nexus.skyline_requests TO nexus_app"
    )
    op.execute("GRANT USAGE ON SEQUENCE nexus.skyline_requests_id_seq TO nexus_app")


def downgrade() -> None:
    for table in (
        "skyline_requests",
        "skyline_provider_state",
        "skyline_latest",
        "skyline_positions",
        "skyline_aircraft",
        "skyline_regions",
    ):
        op.drop_table(table, schema=SCHEMA)
