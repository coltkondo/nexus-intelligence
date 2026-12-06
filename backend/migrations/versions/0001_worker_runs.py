"""Create the scheduler run ledger."""

import sqlalchemy as sa
from alembic import op

revision = "0001_worker_runs"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "worker_runs",
        sa.Column("job_name", sa.String(64), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("job_name", "scheduled_at"),
        schema="nexus",
    )
    op.execute("GRANT SELECT ON nexus.alembic_version TO nexus_app")
    op.execute("GRANT SELECT, INSERT, DELETE ON nexus.worker_runs TO nexus_app")


def downgrade() -> None:
    op.execute("REVOKE SELECT ON nexus.alembic_version FROM nexus_app")
    op.drop_table("worker_runs", schema="nexus")
