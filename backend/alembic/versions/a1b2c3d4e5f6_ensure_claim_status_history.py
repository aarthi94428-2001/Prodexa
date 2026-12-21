"""ensure_claim_status_history_table

Revision ID: a1b2c3d4e5f6
Revises: 9c4a1d2e8b31
Create Date: 2026-12-21 17:25:00.000000

Ensures the claim_status_history table and its indexes exist on fresh PostgreSQL
or SQLite databases created solely through Alembic migrations (fixing the empty
7f00650a874e revision without rewriting existing migration history).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "9c4a1d2e8b31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "claim_status_history" in inspector.get_table_names():
        return

    op.create_table(
        "claim_status_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("claim_id", sa.Integer(), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("changed_by_user_id", sa.Integer(), nullable=True),
        sa.Column("changed_by_email", sa.String(length=255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["changed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["claim_id"], ["warranty_claims.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_claim_status_history_id"), "claim_status_history", ["id"], unique=False)
    op.create_index(op.f("ix_claim_status_history_claim_id"), "claim_status_history", ["claim_id"], unique=False)
    op.create_index(
        op.f("ix_claim_status_history_changed_by_user_id"),
        "claim_status_history",
        ["changed_by_user_id"],
        unique=False,
    )
    op.create_index(op.f("ix_claim_status_history_created_at"), "claim_status_history", ["created_at"], unique=False)
    op.create_index(
        "ix_claim_status_history_claim_created",
        "claim_status_history",
        ["claim_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "claim_status_history" not in inspector.get_table_names():
        return

    op.drop_index("ix_claim_status_history_claim_created", table_name="claim_status_history")
    op.drop_index(op.f("ix_claim_status_history_created_at"), table_name="claim_status_history")
    op.drop_index(op.f("ix_claim_status_history_changed_by_user_id"), table_name="claim_status_history")
    op.drop_index(op.f("ix_claim_status_history_claim_id"), table_name="claim_status_history")
    op.drop_index(op.f("ix_claim_status_history_id"), table_name="claim_status_history")
    op.drop_table("claim_status_history")
