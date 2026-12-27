"""Optional account protection, with no changes to existing account rows."""
from alembic import op
import sqlalchemy as sa

revision = "009"
down_revision = "008"


def upgrade():
    op.create_table(
        "account_security",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("lab_users.id"), unique=True, nullable=False),
        sa.Column("factor", sa.Text),
        sa.Column("last_step", sa.Integer, nullable=False),
        sa.Column("recovery", sa.JSON, nullable=False),
        sa.Column("failures", sa.Integer, nullable=False),
        sa.Column("locked_until", sa.BigInteger, nullable=False),
        sa.Column("imports", sa.Boolean, nullable=False),
    )
    op.create_table(
        "login_sessions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("lab_users.id"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("session_key", sa.String(64), unique=True, nullable=False),
        sa.Column("device", sa.String(160), nullable=False),
        sa.Column("expires", sa.BigInteger, nullable=False),
    )


def downgrade():
    raise RuntimeError("Restore the matching protected backup to retain security settings.")
