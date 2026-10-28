"""enforce single organization owner

Revision ID: da38a2736327
Revises: 625f81f4c681
Create Date: 2026-10-28 14:07:41.899389

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'da38a2736327'
down_revision: Union[str, Sequence[str], None] = '625f81f4c681'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None



def upgrade() -> None:
    """Enforce at most one owner per organization."""
    op.create_index(
        "uq_organization_single_owner",
        "organization_memberships",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("role = 'owner'"),
    )


def downgrade() -> None:
    """Remove the single-owner constraint."""
    op.drop_index(
        "uq_organization_single_owner",
        table_name="organization_memberships",
    )
