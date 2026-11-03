
"""add approval action step uniqueness

Revision ID: ef5b42bcfa9e
Revises: a81185049d75
Create Date: 2026-11-03 13:07:42.392269

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'ef5b42bcfa9e'
down_revision: Union[str, Sequence[str], None] = 'a81185049d75'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    op.create_unique_constraint(
        'uq_approval_action_request_step',
        'approval_actions',
        ['request_id', 'step_order'],
    )


def downgrade() -> None:
    """Downgrade schema."""

    op.drop_constraint(
        'uq_approval_action_request_step',
        'approval_actions',
        type_='unique',
    )