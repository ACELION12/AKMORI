
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.models.approval_workflow import ApprovalWorkflow
from app.models.approval_workflow_version_config import (
    ApprovalWorkflowVersionConfig,
)
from app.schemas.approval import (
    ApprovalWorkflowCreate,
    ApprovalWorkflowUpdate,
)
from app.services.approval_service import (
    create_approval_workflow,
    list_approval_workflows,
    update_approval_workflow,
)


def sample_workflow_data():
    return ApprovalWorkflowCreate(
        name="Purchase Approval",
        description="Approval for purchases",
        steps=[
            {"approver_user_id": 11, "name": "Manager Approval"},
            {"approver_user_id": 12, "name": "Finance Approval"},
        ],
    )


def test_create_workflow_success():
    db = MagicMock()

    workflow = MagicMock(spec=ApprovalWorkflow)
    workflow.id = 1

    with (
        patch(
            "app.services.approval_service.require_organization_roles"
        ) as mock_authorization,
        patch(
            "app.services.approval_service._validate_approvers"
        ) as mock_validation,
        patch(
            "app.services.approval_service.ApprovalWorkflow",
            return_value=workflow,
        ),
        patch(
            "app.services.approval_service._create_workflow_steps"
        ) as mock_steps,
    ):
        result = create_approval_workflow(
            db=db,
            organization_id=10,
            actor_user_id=7,
            workflow_data=sample_workflow_data(),
        )

    assert result is workflow

    mock_authorization.assert_called_once_with(
        db=db,
        organization_id=10,
        user_id=7,
        allowed_roles={"owner", "admin"},
    )

    mock_validation.assert_called_once()

    added_objects = [
        call.args[0] for call in db.add.call_args_list
    ]

    assert len(added_objects) == 2
    assert added_objects[0] is workflow
    assert isinstance(
        added_objects[1],
        ApprovalWorkflowVersionConfig,
    )
    assert added_objects[1].workflow_id == workflow.id
    assert added_objects[1].version == 1
    assert added_objects[1].auto_create_task is False

    db.flush.assert_called_once()
    mock_steps.assert_called_once()
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(workflow)


def test_create_workflow_rejects_unauthorized_user():
    db = MagicMock()

    with patch(
        "app.services.approval_service.require_organization_roles",
        side_effect=PermissionError("Permission denied."),
    ):
        with pytest.raises(PermissionError):
            create_approval_workflow(
                db=db,
                organization_id=10,
                actor_user_id=8,
                workflow_data=sample_workflow_data(),
            )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_create_workflow_rejects_invalid_approver():
    db = MagicMock()

    with (
        patch(
            "app.services.approval_service.require_organization_roles"
        ),
        patch(
            "app.services.approval_service._validate_approvers",
            side_effect=ValueError("Approver is not a member."),
        ),
    ):
        with pytest.raises(ValueError, match="not a member"):
            create_approval_workflow(
                db=db,
                organization_id=10,
                actor_user_id=7,
                workflow_data=sample_workflow_data(),
            )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_create_workflow_rolls_back_on_database_error():
    db = MagicMock()
    db.commit.side_effect = SQLAlchemyError("Database failure")

    workflow = MagicMock(spec=ApprovalWorkflow)
    workflow.id = 1

    with (
        patch(
            "app.services.approval_service.require_organization_roles"
        ),
        patch(
            "app.services.approval_service._validate_approvers"
        ),
        patch(
            "app.services.approval_service.ApprovalWorkflow",
            return_value=workflow,
        ),
        patch(
            "app.services.approval_service._create_workflow_steps"
        ),
    ):
        with pytest.raises(SQLAlchemyError):
            create_approval_workflow(
                db=db,
                organization_id=10,
                actor_user_id=7,
                workflow_data=sample_workflow_data(),
            )

    db.rollback.assert_called_once()


def test_list_workflows_returns_organization_workflows():
    db = MagicMock()
    expected_workflows = [
        MagicMock(spec=ApprovalWorkflow),
        MagicMock(spec=ApprovalWorkflow),
    ]
    db.scalars.return_value.all.return_value = expected_workflows

    with patch(
        "app.services.approval_service.require_organization_membership"
    ) as mock_membership:
        result = list_approval_workflows(
            db=db,
            organization_id=10,
            actor_user_id=7,
        )

    assert result == expected_workflows

    mock_membership.assert_called_once_with(
        db=db,
        organization_id=10,
        user_id=7,
    )

    statement = db.scalars.call_args.args[0]
    compiled = str(
        statement.compile(compile_kwargs={"literal_binds": True})
    )

    assert "approval_workflows.organization_id = 10" in compiled


def test_list_workflows_rejects_non_member():
    db = MagicMock()

    with patch(
        "app.services.approval_service.require_organization_membership",
        side_effect=PermissionError("Not a member."),
    ):
        with pytest.raises(PermissionError):
            list_approval_workflows(
                db=db,
                organization_id=10,
                actor_user_id=8,
            )

    db.scalars.assert_not_called()


def test_update_workflow_metadata_without_new_version():
    db = MagicMock()

    workflow = SimpleNamespace(
        id=1,
        name="Old Name",
        description="Old description",
        current_version=1,
    )

    db.scalar.side_effect = [workflow, None]

    with patch(
        "app.services.approval_service.require_organization_roles"
    ):
        result = update_approval_workflow(
            db=db,
            organization_id=10,
            workflow_id=1,
            actor_user_id=7,
            workflow_data=ApprovalWorkflowUpdate(
                name="Updated Purchase Approval"
            ),
        )

    assert result.name == "Updated Purchase Approval"
    assert result.current_version == 1
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(workflow)


def test_update_workflow_steps_creates_new_version():
    db = MagicMock()

    workflow = SimpleNamespace(
        id=1,
        name="Purchase Approval",
        description="Purchase workflow",
        current_version=1,
    )

    db.scalar.side_effect = [workflow, None]

    new_steps = [
        {"approver_user_id": 13, "name": "Department Approval"},
        {"approver_user_id": 14, "name": "Finance Approval"},
    ]

    with (
        patch(
            "app.services.approval_service.require_organization_roles"
        ),
        patch(
            "app.services.approval_service._validate_approvers"
        ) as mock_validation,
        patch(
            "app.services.approval_service._create_workflow_steps"
        ) as mock_create_steps,
    ):
        result = update_approval_workflow(
            db=db,
            organization_id=10,
            workflow_id=1,
            actor_user_id=7,
            workflow_data=ApprovalWorkflowUpdate(steps=new_steps),
        )

    assert result.current_version == 2

    mock_validation.assert_called_once()
    mock_create_steps.assert_called_once_with(
        db=db,
        workflow_id=1,
        version=2,
        steps=mock_validation.call_args[0][2]
        if mock_validation.call_args.args
        else mock_validation.call_args.kwargs["steps"],
    )

    db.commit.assert_called_once()


def test_update_workflow_rejects_missing_workflow():
    db = MagicMock()
    db.scalar.return_value = None

    with patch(
        "app.services.approval_service.require_organization_roles"
    ):
        with pytest.raises(LookupError, match="not found"):
            update_approval_workflow(
                db=db,
                organization_id=10,
                workflow_id=999,
                actor_user_id=7,
                workflow_data=ApprovalWorkflowUpdate(
                    name="Updated Workflow"
                ),
            )

    db.commit.assert_not_called()


def test_update_workflow_rolls_back_on_database_error():
    db = MagicMock()
    db.commit.side_effect = SQLAlchemyError("Database failure")

    workflow = SimpleNamespace(
        id=1,
        name="Purchase Approval",
        description="Purchase workflow",
        current_version=1,
    )

    db.scalar.side_effect = [workflow, None]

    with patch(
        "app.services.approval_service.require_organization_roles"
    ):
        with pytest.raises(SQLAlchemyError):
            update_approval_workflow(
                db=db,
                organization_id=10,
                workflow_id=1,
                actor_user_id=7,
                workflow_data=ApprovalWorkflowUpdate(
                    name="Updated Workflow"
                ),
            )

    db.rollback.assert_called_once()
