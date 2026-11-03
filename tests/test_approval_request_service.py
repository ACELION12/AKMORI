
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.models.approval_request import ApprovalAction, ApprovalRequest
from app.schemas.approval import (
    ApprovalDecisionCreate,
    ApprovalRequestCreate,
)
from app.services.approval_service import (
    create_approval_request,
    decide_approval_request,
)


def sample_request_data():
    return ApprovalRequestCreate(
        workflow_id=5,
        title="Purchase Approval",
        description="Purchase new equipment",
    )


def sample_decision(decision="approve"):
    return ApprovalDecisionCreate(
        decision=decision,
        comments="Reviewed and confirmed.",
        signature_attestation=True,
    )


def sample_workflow():
    return SimpleNamespace(
        id=5,
        current_version=2,
        is_active=True,
    )


def sample_request():
    return SimpleNamespace(
        id=20,
        organization_id=10,
        workflow_id=5,
        workflow_version=2,
        requester_id=7,
        title="Purchase Approval",
        status="pending",
        current_step=1,
        completed_at=None,
    )


def test_create_approval_request_success():
    db = MagicMock()

    workflow = sample_workflow()
    first_step = SimpleNamespace(step_order=1)

    db.scalar.side_effect = [workflow, first_step]

    with patch(
        "app.services.approval_service.require_organization_membership"
    ) as mock_membership:
        result = create_approval_request(
            db=db,
            organization_id=10,
            actor_user_id=7,
            request_data=sample_request_data(),
        )

    mock_membership.assert_called_once_with(
        db=db,
        organization_id=10,
        user_id=7,
    )

    created_request = db.add.call_args.args[0]

    assert isinstance(created_request, ApprovalRequest)
    assert created_request.organization_id == 10
    assert created_request.workflow_id == 5
    assert created_request.workflow_version == 2
    assert created_request.requester_id == 7
    assert created_request.status == "pending"
    assert created_request.current_step == 1

    assert result is created_request
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(created_request)


def test_create_request_rejects_inactive_workflow():
    db = MagicMock()

    workflow = sample_workflow()
    workflow.is_active = False
    db.scalar.return_value = workflow

    with patch(
        "app.services.approval_service.require_organization_membership"
    ):
        with pytest.raises(ValueError, match="inactive"):
            create_approval_request(
                db=db,
                organization_id=10,
                actor_user_id=7,
                request_data=sample_request_data(),
            )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_create_request_rejects_workflow_without_first_step():
    db = MagicMock()
    db.scalar.side_effect = [sample_workflow(), None]

    with patch(
        "app.services.approval_service.require_organization_membership"
    ):
        with pytest.raises(ValueError, match="no valid approval steps"):
            create_approval_request(
                db=db,
                organization_id=10,
                actor_user_id=7,
                request_data=sample_request_data(),
            )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_create_request_rejects_workflow_from_another_organization():
    db = MagicMock()
    db.scalar.return_value = None

    with patch(
        "app.services.approval_service.require_organization_membership"
    ):
        with pytest.raises(LookupError, match="not found"):
            create_approval_request(
                db=db,
                organization_id=10,
                actor_user_id=7,
                request_data=sample_request_data(),
            )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_approver_can_approve_and_advance_to_next_step():
    db = MagicMock()

    request = sample_request()

    current_step = SimpleNamespace(
        approver_user_id=11,
        step_order=1,
    )

    next_step = SimpleNamespace(
        approver_user_id=12,
        step_order=2,
    )

    db.scalar.side_effect = [request, current_step, next_step]

    with patch(
        "app.services.approval_service.require_organization_membership"
    ):
        result = decide_approval_request(
            db=db,
            organization_id=10,
            request_id=20,
            actor_user_id=11,
            decision_data=sample_decision("approve"),
        )

    action = db.add.call_args.args[0]

    assert isinstance(action, ApprovalAction)
    assert action.request_id == 20
    assert action.step_order == 1
    assert action.approver_user_id == 11
    assert action.decision == "approve"
    assert action.signature_attestation is True

    assert result.current_step == 2
    assert result.status == "pending"
    assert result.completed_at is None

    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(request)


def test_final_approver_completes_request():
    db = MagicMock()

    request = sample_request()
    request.current_step = 2

    current_step = SimpleNamespace(
        approver_user_id=12,
        step_order=2,
    )

    db.scalar.side_effect = [request, current_step, None]

    with patch(
        "app.services.approval_service.require_organization_membership"
    ):
        result = decide_approval_request(
            db=db,
            organization_id=10,
            request_id=20,
            actor_user_id=12,
            decision_data=sample_decision("approve"),
        )

    assert result.status == "approved"
    assert result.current_step == 2
    assert result.completed_at is not None

    db.commit.assert_called_once()


def test_approver_can_reject_request():
    db = MagicMock()

    request = sample_request()

    current_step = SimpleNamespace(
        approver_user_id=11,
        step_order=1,
    )

    db.scalar.side_effect = [request, current_step]

    with patch(
        "app.services.approval_service.require_organization_membership"
    ):
        result = decide_approval_request(
            db=db,
            organization_id=10,
            request_id=20,
            actor_user_id=11,
            decision_data=sample_decision("reject"),
        )

    action = db.add.call_args.args[0]

    assert action.decision == "reject"
    assert result.status == "rejected"
    assert result.completed_at is not None

    db.commit.assert_called_once()


def test_unassigned_user_cannot_decide_request():
    db = MagicMock()

    request = sample_request()

    current_step = SimpleNamespace(
        approver_user_id=11,
        step_order=1,
    )

    db.scalar.side_effect = [request, current_step]

    with patch(
        "app.services.approval_service.require_organization_membership"
    ):
        with pytest.raises(PermissionError, match="not authorized"):
            decide_approval_request(
                db=db,
                organization_id=10,
                request_id=20,
                actor_user_id=99,
                decision_data=sample_decision(),
            )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_completed_request_cannot_receive_another_decision():
    db = MagicMock()

    request = sample_request()
    request.status = "approved"

    db.scalar.return_value = request

    with patch(
        "app.services.approval_service.require_organization_membership"
    ):
        with pytest.raises(ValueError, match="no longer pending"):
            decide_approval_request(
                db=db,
                organization_id=10,
                request_id=20,
                actor_user_id=11,
                decision_data=sample_decision(),
            )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_decision_rolls_back_on_database_error():
    db = MagicMock()
    db.commit.side_effect = SQLAlchemyError("Database failure")

    request = sample_request()

    current_step = SimpleNamespace(
        approver_user_id=11,
        step_order=1,
    )

    next_step = SimpleNamespace(
        approver_user_id=12,
        step_order=2,
    )

    db.scalar.side_effect = [request, current_step, next_step]

    with patch(
        "app.services.approval_service.require_organization_membership"
    ):
        with pytest.raises(SQLAlchemyError):
            decide_approval_request(
                db=db,
                organization_id=10,
                request_id=20,
                actor_user_id=11,
                decision_data=sample_decision(),
            )

    db.rollback.assert_called_once()
