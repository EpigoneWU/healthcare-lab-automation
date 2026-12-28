"""Append-only decisions for unordered pairs."""
from alembic import op
import sqlalchemy as sa

revision = "010"
down_revision = "009"


def upgrade():
    op.create_table(
        "pair_decisions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("left_id", sa.Integer, sa.ForeignKey("lab_records.id"), nullable=False),
        sa.Column("right_id", sa.Integer, sa.ForeignKey("lab_records.id"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("verdict", sa.String(16), nullable=False),
        sa.Column("actor", sa.String(64), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("left_id", "right_id", "version"),
    )


def downgrade():
    raise RuntimeError("Restore a protected backup to retain decision history.")
