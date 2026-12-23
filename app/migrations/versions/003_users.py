"""Local accounts and audit attribution. Historical actors remain unknown."""
import sqlalchemy as sa
from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "lab_users" not in inspector.get_table_names():
        op.create_table(
            "lab_users",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("username", sa.String(48), nullable=False, unique=True),
            sa.Column("password_hash", sa.Text, nullable=False),
            sa.Column("role", sa.String(12), nullable=False),
            sa.Column("active", sa.Boolean, nullable=False),
            sa.Column("version", sa.Integer, nullable=False),
        )
    if "actor" not in {c["name"] for c in inspector.get_columns("activity")}:
        op.add_column("activity", sa.Column("actor", sa.String(64)))


def downgrade():
    raise RuntimeError("Restore a backup to preserve accounts and audit attribution.")
