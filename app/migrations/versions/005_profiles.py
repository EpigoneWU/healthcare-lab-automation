"""Optional synthetic profile details. No changes to imported records."""
import sqlalchemy as sa
from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.create_table(
        "patient_profiles",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("patient_id", sa.Text, nullable=False, unique=True),
        sa.Column("alias", sa.String(80), nullable=False),
        sa.Column("birth_year", sa.Integer),
        sa.Column("version", sa.Integer, nullable=False),
    )
    op.create_index("ix_patient_history", "lab_records", ["patient_id", "imported_at", "id"])


def downgrade():
    raise RuntimeError("Restore the pre-upgrade backup to preserve profile details.")
