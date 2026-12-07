"""Store USGS observations and collector health."""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002_earthquakes"
down_revision = "0001_worker_runs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "earthquakes",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("source_event_id", sa.String(128), nullable=False),
        sa.Column("source_name", sa.String(32), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("place", sa.String(512)),
        sa.Column(
            "location",
            Geometry("POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("magnitude", sa.Float()),
        sa.Column("depth_km", sa.Float()),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_updated_at", sa.DateTime(timezone=True)),
        sa.Column("first_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_url", sa.String(512), nullable=False),
        sa.Column("source_metadata", JSONB(), nullable=False),
        sa.UniqueConstraint(
            "source_name", "source_event_id", name="uq_earthquakes_source_event"
        ),
        schema="nexus",
    )
    op.create_index(
        "ix_earthquakes_location",
        "earthquakes",
        ["location"],
        schema="nexus",
        postgresql_using="gist",
    )
    op.create_index(
        "ix_earthquakes_occurred", "earthquakes", ["occurred_at", "id"], schema="nexus"
    )
    op.create_table(
        "collection_state",
        sa.Column("source_name", sa.String(32), primary_key=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("feed_generated_at", sa.DateTime(timezone=True)),
        sa.Column(
            "consecutive_failures", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("total_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(64)),
        sa.Column("last_event_count", sa.Integer()),
        sa.Column("last_invalid_count", sa.Integer()),
        schema="nexus",
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nexus.earthquakes, nexus.collection_state TO nexus_app"
    )
    op.execute("GRANT USAGE ON SEQUENCE nexus.earthquakes_id_seq TO nexus_app")


def downgrade():
    op.drop_table("collection_state", schema="nexus")
    op.drop_table("earthquakes", schema="nexus")
