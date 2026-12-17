"""Add moderator actions and action audit logs

Revision ID: a7c4e9d2b1f0
Revises: f3e2d1c4b5a6
Create Date: 2026-12-17 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'a7c4e9d2b1f0'
down_revision: Union[str, Sequence[str], None] = 'f3e2d1c4b5a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'moderator_actions',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('moderator_id', sa.UUID(), nullable=False),
        sa.Column('platform', sa.String(), nullable=False),
        sa.Column('type', sa.String(), nullable=False),
        sa.Column('params', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('context', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('requires_approval', sa.Boolean(), nullable=False),
        sa.Column('requester', sa.String(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['moderator_id'], ['moderators.id'], ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_moderator_actions_moderator_id'),
        'moderator_actions',
        ['moderator_id'],
        unique=False,
    )
    op.create_table(
        'moderator_action_audit_logs',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('action_id', sa.UUID(), nullable=False),
        sa.Column('moderator_id', sa.UUID(), nullable=False),
        sa.Column('event', sa.String(), nullable=False),
        sa.Column('requester', sa.String(), nullable=False),
        sa.Column('attempt', sa.Integer(), nullable=True),
        sa.Column('detail', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_moderator_action_audit_logs_action_id'),
        'moderator_action_audit_logs',
        ['action_id'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        op.f('ix_moderator_action_audit_logs_action_id'),
        table_name='moderator_action_audit_logs',
    )
    op.drop_table('moderator_action_audit_logs')
    op.drop_index(
        op.f('ix_moderator_actions_moderator_id'), table_name='moderator_actions'
    )
    op.drop_table('moderator_actions')
