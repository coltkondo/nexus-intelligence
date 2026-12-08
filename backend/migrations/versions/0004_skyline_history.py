"""Add retained per-region snapshot counts for regional traffic history."""

import sqlalchemy as sa
from alembic import op

revision = "0004_skyline_history"
down_revision = "0003_skyline"
branch_labels = None
depends_on = None

SCHEMA = "nexus"


def upgrade() -> None:
    op.create_table(
        "skyline_region_snapshots",
        sa.Column(
            "region_slug",
            sa.String(32),
            sa.ForeignKey("nexus.skyline_regions.slug"),
            primary_key=True,
        ),
        sa.Column("collected_at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("airborne", sa.Integer(), nullable=False),
        sa.Column("on_ground", sa.Integer(), nullable=False),
        sa.Column("ground_status_unknown", sa.Integer(), nullable=False),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_nexus_skyline_region_snapshots_collected_at",
        "skyline_region_snapshots",
        ["collected_at"],
        schema=SCHEMA,
    )
    op.execute(
        "GRANT SELECT, INSERT, DELETE ON nexus.skyline_region_snapshots TO nexus_app"
    )


def downgrade() -> None:
    op.drop_table("skyline_region_snapshots", schema=SCHEMA)
