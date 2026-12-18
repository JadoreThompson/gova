"""Add moderator action stats index

Revision ID: c1d2e3f4a5b6
Revises: a7c4e9d2b1f0
Create Date: 2026-12-18 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c1d2e3f4a5b6'
down_revision: Union[str, Sequence[str], None] = 'a7c4e9d2b1f0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index(
        'ix_moderator_actions_moderator_id_created_at_status',
        'moderator_actions',
        ['moderator_id', 'created_at', 'status'],
        unique=False,
    )
    # The composite index covers moderator_id lookups as its leading column.
    op.drop_index(
        op.f('ix_moderator_actions_moderator_id'),
        table_name='moderator_actions',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.create_index(
        op.f('ix_moderator_actions_moderator_id'),
        'moderator_actions',
        ['moderator_id'],
        unique=False,
    )
    op.drop_index(
        'ix_moderator_actions_moderator_id_created_at_status',
        table_name='moderator_actions',
    )
