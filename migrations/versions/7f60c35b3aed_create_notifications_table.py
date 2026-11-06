
"""create notifications table

Revision ID: 7f60c35b3aed
Revises: 4b2a2e76e215
Create Date: 2026-11-06 16:54:31.570013

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7f60c35b3aed'
down_revision: Union[str, Sequence[str], None] = '4b2a2e76e215'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    op.create_table(
        'notifications',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=False),
        sa.Column('recipient_id', sa.Integer(), nullable=False),
        sa.Column('actor_id', sa.Integer(), nullable=True),
        sa.Column('event_type', sa.String(length=50), nullable=False),
        sa.Column('title', sa.String(length=150), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('resource_type', sa.String(length=50), nullable=False),
        sa.Column('resource_id', sa.Integer(), nullable=True),
        sa.Column('is_read', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ['actor_id'],
            ['users.id'],
            ondelete='SET NULL',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['recipient_id'],
            ['users.id'],
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id'),
    )

    op.create_index(
        op.f('ix_notifications_id'),
        'notifications',
        ['id'],
        unique=False,
    )

    op.create_index(
        'ix_notifications_organization',
        'notifications',
        ['organization_id'],
        unique=False,
    )

    op.create_index(
        'ix_notifications_recipient_created',
        'notifications',
        ['recipient_id', 'created_at'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""

    op.drop_index(
        'ix_notifications_recipient_created',
        table_name='notifications',
    )

    op.drop_index(
        'ix_notifications_organization',
        table_name='notifications',
    )

    op.drop_index(
        op.f('ix_notifications_id'),
        table_name='notifications',
    )

    op.drop_table('notifications')
