"""Aggregate report snapshots and opt-in worker schedules."""
from alembic import op
import sqlalchemy as sa

revision = "007"
down_revision = "006"


def upgrade():
    op.create_table(
        "reports",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sa.String(64), nullable=False),
        sa.Column("period", sa.String(16), nullable=False),
        sa.Column("start", sa.Date, nullable=False),
        sa.Column("end", sa.Date, nullable=False),
        sa.Column("snapshot", sa.JSON, nullable=False),
        sa.Column("scheduled_key", sa.String(40), unique=True),
    )
    op.create_table(
        "report_schedules",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("period", sa.String(16), nullable=False, unique=True),
        sa.Column("next_run", sa.Date),
        sa.Column("version", sa.Integer, nullable=False),
    )


def downgrade():
    raise RuntimeError("Restore the backup taken before reporting was enabled.")
