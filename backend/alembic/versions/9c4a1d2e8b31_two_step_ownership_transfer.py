"""two_step_ownership_transfer

Revision ID: 9c4a1d2e8b31
Revises: 7f00650a874e
Create Date: 2026-12-15 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9c4a1d2e8b31"
down_revision: Union[str, None] = "7f00650a874e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "ownership_transfers",
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "ownership_transfers",
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_transfers_to_user_status",
        "ownership_transfers",
        ["to_user_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_transfers_product_status",
        "ownership_transfers",
        ["product_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_transfers_product_status", table_name="ownership_transfers")
    op.drop_index("ix_transfers_to_user_status", table_name="ownership_transfers")
    op.drop_column("ownership_transfers", "responded_at")
    op.drop_column("ownership_transfers", "accepted_at")
