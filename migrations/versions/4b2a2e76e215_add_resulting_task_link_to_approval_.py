
"""add resulting task link to approval requests

Revision ID: 4b2a2e76e215
Revises: 117bd96fd0c3
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4b2a2e76e215"
down_revision: Union[str, Sequence[str], None] = "117bd96fd0c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add the resulting task reference to approval requests.
    op.add_column(
        "approval_requests",
        sa.Column("resulting_task_id", sa.Integer(), nullable=True),
    )

    op.create_unique_constraint(
        "uq_approval_requests_resulting_task_id",
        "approval_requests",
        ["resulting_task_id"],
    )

    op.create_foreign_key(
        "fk_approval_requests_resulting_task_id_tasks",
        "approval_requests",
        "tasks",
        ["resulting_task_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # Preserve historical workflow configuration references.
    op.drop_constraint(
        "approval_workflow_version_configs_assigned_to_fkey",
        "approval_workflow_version_configs",
        type_="foreignkey",
    )

    op.drop_constraint(
        "approval_workflow_version_configs_project_id_fkey",
        "approval_workflow_version_configs",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "fk_workflow_version_configs_assigned_to_users",
        "approval_workflow_version_configs",
        "users",
        ["assigned_to"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.create_foreign_key(
        "fk_workflow_version_configs_project_id_projects",
        "approval_workflow_version_configs",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_approval_requests_resulting_task_id_tasks",
        "approval_requests",
        type_="foreignkey",
    )

    op.drop_constraint(
        "uq_approval_requests_resulting_task_id",
        "approval_requests",
        type_="unique",
    )

    op.drop_column(
        "approval_requests",
        "resulting_task_id",
    )

    # Restore the original workflow configuration foreign keys.
    op.drop_constraint(
        "fk_workflow_version_configs_assigned_to_users",
        "approval_workflow_version_configs",
        type_="foreignkey",
    )

    op.drop_constraint(
        "fk_workflow_version_configs_project_id_projects",
        "approval_workflow_version_configs",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "approval_workflow_version_configs_assigned_to_fkey",
        "approval_workflow_version_configs",
        "users",
        ["assigned_to"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_foreign_key(
        "approval_workflow_version_configs_project_id_fkey",
        "approval_workflow_version_configs",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
