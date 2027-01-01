"""Optional review ownership. Existing reviews keep their stages."""
from alembic import op
import sqlalchemy as sa

revision = "011"
down_revision = "010"


def upgrade():
    op.create_table(
        "review_assignments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("record_id", sa.Integer, sa.ForeignKey("lab_records.id"), unique=True, nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("lab_users.id"), index=True),
        sa.Column("priority", sa.String(8), nullable=False),
        sa.Column("due", sa.Date),
        sa.Column("version", sa.Integer, nullable=False),
    )


def downgrade():
    raise RuntimeError("Restore a protected backup to retain assignments.")
