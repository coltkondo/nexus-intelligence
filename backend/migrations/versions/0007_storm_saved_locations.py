"""Add STORM saved-location ownership.

Configured locations remain operator-owned. Browser-created monitoring
locations are marked as user-owned so the collector does not disable them when
it reconciles the configured list.
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_storm_saved_locations"
down_revision = "0006_storm"
branch_labels = None
depends_on = None

SCHEMA = "nexus"


def upgrade() -> None:
    op.add_column(
        "storm_locations",
        sa.Column("origin", sa.String(16), nullable=False, server_default="config"),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_storm_locations_origin",
        "storm_locations",
        "origin IN ('config', 'user')",
        schema=SCHEMA,
    )
    op.execute("GRANT DELETE ON nexus.storm_locations TO nexus_app")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON nexus.storm_locations FROM nexus_app")
    op.drop_constraint(
        "ck_storm_locations_origin", "storm_locations", type_="check", schema=SCHEMA
    )
    op.drop_column("storm_locations", "origin", schema=SCHEMA)
