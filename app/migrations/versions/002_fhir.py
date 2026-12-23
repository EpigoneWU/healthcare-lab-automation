"""Keep only the normalized FHIR provenance required for re-export."""
from alembic import op
import sqlalchemy as sa

revision = "002"
down_revision = "001"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "fhir_meta" not in {col["name"] for col in inspector.get_columns("lab_records")}:
        op.add_column("lab_records", sa.Column("fhir_meta", sa.JSON(), nullable=True))
    if "skipped_unsupported" not in {col["name"] for col in inspector.get_columns("activity")}:
        op.add_column("activity", sa.Column("skipped_unsupported", sa.Integer(),
                                           server_default="0", nullable=False))


def downgrade():
    raise RuntimeError("Restore a backup to avoid losing FHIR provenance.")
