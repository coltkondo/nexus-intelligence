"""Add STORM alert intelligence and zone geometry.

Official alert text and classifications remain provider-owned. This migration
adds display ordering, preserved update snapshots, and cached NWS zone
boundaries used when a provider alert has no direct polygon.
"""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0008_storm_alert_intelligence"
down_revision = "0007_storm_saved_locations"
branch_labels = None
depends_on = None

SCHEMA = "nexus"


def upgrade() -> None:
    op.add_column(
        "storm_alerts",
        sa.Column("issuing_office", sa.String(160)),
        schema=SCHEMA,
    )
    op.add_column(
        "storm_alerts",
        sa.Column(
            "references",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        schema=SCHEMA,
    )
    op.add_column(
        "storm_alerts",
        sa.Column("source_url", sa.String(1024)),
        schema=SCHEMA,
    )
    op.add_column(
        "storm_alerts",
        sa.Column(
            "display_priority",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        schema=SCHEMA,
    )
    op.add_column(
        "storm_alerts",
        sa.Column("content_hash", sa.String(64)),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_alerts_display",
        "storm_alerts",
        ["display_priority", "sent_at"],
        schema=SCHEMA,
    )
    op.add_column(
        "storm_alert_geometries",
        sa.Column(
            "quality",
            sa.String(24),
            nullable=False,
            server_default="direct",
        ),
        schema=SCHEMA,
    )
    op.add_column(
        "storm_alert_geometries",
        sa.Column(
            "zone_ids",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        schema=SCHEMA,
    )
    op.add_column(
        "storm_alert_geometries",
        sa.Column(
            "resolved_zone_ids",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "storm_alert_versions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "alert_id",
            sa.BigInteger(),
            sa.ForeignKey(f"{SCHEMA}.storm_alerts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("event", sa.String(160), nullable=False),
        sa.Column("headline", sa.String(512)),
        sa.Column("severity", sa.String(24)),
        sa.Column("status", sa.String(24)),
        sa.Column("message_type", sa.String(24)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_url", sa.String(1024)),
        sa.Column("geometry_quality", sa.String(24), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint(
            "alert_id", "content_hash", name="uq_storm_alert_versions_hash"
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_alert_versions_alert",
        "storm_alert_versions",
        ["alert_id", "received_at"],
        schema=SCHEMA,
    )
    op.create_table(
        "storm_zones",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("zone_id", sa.String(32), nullable=False),
        sa.Column("zone_type", sa.String(16), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("state", sa.String(8)),
        sa.Column(
            "geometry",
            Geometry("MULTIPOLYGON", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("source_url", sa.String(1024), nullable=False),
        sa.Column("source_metadata", postgresql.JSONB(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider", "zone_id", name="uq_storm_zones_provider_id"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_storm_zones_geometry",
        "storm_zones",
        ["geometry"],
        schema=SCHEMA,
        postgresql_using="gist",
    )
    op.create_index(
        "ix_storm_zones_type",
        "storm_zones",
        ["zone_type", "zone_id"],
        schema=SCHEMA,
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "nexus.storm_alert_versions, nexus.storm_zones TO nexus_app"
    )
    op.execute(
        "GRANT USAGE ON SEQUENCE nexus.storm_alert_versions_id_seq, "
        "nexus.storm_zones_id_seq TO nexus_app"
    )


def downgrade() -> None:
    op.drop_table("storm_zones", schema=SCHEMA)
    op.drop_table("storm_alert_versions", schema=SCHEMA)
    op.drop_index(
        "ix_storm_alerts_display",
        table_name="storm_alerts",
        schema=SCHEMA,
    )
    op.drop_column("storm_alert_geometries", "resolved_zone_ids", schema=SCHEMA)
    op.drop_column("storm_alert_geometries", "zone_ids", schema=SCHEMA)
    op.drop_column("storm_alert_geometries", "quality", schema=SCHEMA)
    op.drop_column("storm_alerts", "content_hash", schema=SCHEMA)
    op.drop_column("storm_alerts", "display_priority", schema=SCHEMA)
    op.drop_column("storm_alerts", "source_url", schema=SCHEMA)
    op.drop_column("storm_alerts", "references", schema=SCHEMA)
    op.drop_column("storm_alerts", "issuing_office", schema=SCHEMA)
