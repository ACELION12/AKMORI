
"""add task archive timestamp

Revision ID: 882fb6b486c8
Revises: 21d0b606584c
Create Date: 2026-11-02 11:24:11.435286

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '882fb6b486c8'
down_revision: Union[str, Sequence[str], None] = '21d0b606584c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'tasks',
        sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('tasks', 'archived_at')
