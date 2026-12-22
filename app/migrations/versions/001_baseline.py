"""Adopt existing SQLite tables and initialize new databases."""

from alembic import op
import sqlalchemy as sa

revision = "001"
down_revision = None


def upgrade():
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "lab_records" not in existing:
        op.create_table(
            "lab_records",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("source_id", sa.Text, nullable=False),
            sa.Column("patient_id", sa.Text, nullable=False),
            sa.Column("test_code", sa.Text, nullable=False),
            sa.Column("result_raw", sa.Text, nullable=False),
            sa.Column("unit", sa.Text, nullable=False),
            sa.Column("status", sa.String(12), nullable=False),
            sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_lab_records_source_id", "lab_records", ["source_id"], unique=True)
    if "validation_issues" not in existing:
        op.create_table(
            "validation_issues",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("record_id", sa.Integer, sa.ForeignKey("lab_records.id"), nullable=False),
            sa.Column("code", sa.String(50), nullable=False),
            sa.Column("message", sa.Text, nullable=False),
        )
    if "activity" not in existing:
        op.create_table(
            "activity",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("action", sa.String(16), nullable=False),
            sa.Column("channel", sa.String(8), nullable=False),
            sa.Column("filename", sa.Text, nullable=False),
            sa.Column("outcome", sa.String(16), nullable=False),
            *(sa.Column(name, sa.Integer, nullable=False)
              for name in ("imported", "invalid", "skipped_duplicates", "exported")),
            sa.Column("error", sa.Text),
        )
        op.create_index("ix_activity_action", "activity", ["action"])


def downgrade():
    raise RuntimeError("The baseline may contain pre-existing data. Restore a backup instead.")
