"""Synthetic cancer cases with an ordered event history."""
import sqlalchemy as sa
from alembic import op

revision = "006"
down_revision = "005"


def upgrade():
    op.create_table(
        "cancer_cases",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("patient_id", sa.Text, nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("diagnosed", sa.Date, nullable=False),
        sa.Column("events", sa.JSON, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.UniqueConstraint("patient_id", "category", "diagnosed"),
    )


def downgrade():
    raise RuntimeError("Restore a pre-registry backup to avoid losing case histories.")
