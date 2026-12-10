"""Add website feedback submissions."""

from alembic import op
import sqlalchemy as sa

revision = "0002_feedback_entries"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("feedback_entries"):
        op.create_table(
            "feedback_entries",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=True),
            sa.Column("email", sa.String(length=320), nullable=True),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )


def downgrade() -> None:
    op.drop_table("feedback_entries")
