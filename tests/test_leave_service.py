
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.models.leave_request import LeaveRequest
from app.schemas.leave import LeaveRequestCreate
from app.services.leave_service import (
    create_leave_request,
    get_leave_request,
    list_leave_requests,
)


def valid_leave_data():
    return LeaveRequestCreate(
        workflow_id=5,
        leave_type="annual",
        start_date=date.today() + timedelta(days=2),
        end_date=date.today() + timedelta(days=4),
        reason="Family vacation",
    )


def test_create_leave_request_success():
    db = MagicMock()
    approval_request = SimpleNamespace(id=50)
    leave_request = MagicMock(spec=LeaveRequest)

    with (
        patch(
            "app.services.leave_service.require_organization_membership"
        ),
        patch(
            "app.services.leave_service.create_approval_request",
            return_value=approval_request,
        ) as create_approval,
        patch(
            "app.services.leave_service.LeaveRequest",
            return_value=leave_request,
        ),
    ):
        result = create_leave_request(
            db=db,
            organization_id=10,
            actor_user_id=7,
            leave_data=valid_leave_data(),
        )

    assert result is leave_request

    create_approval.assert_called_once()
    assert create_approval.call_args.kwargs["commit"] is False

    db.add.assert_called_once_with(leave_request)
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(leave_request)


def test_create_leave_request_rejects_past_date():
    db = MagicMock()

    leave_data = LeaveRequestCreate(
        workflow_id=5,
        leave_type="annual",
        start_date=date.today() - timedelta(days=1),
        end_date=date.today() + timedelta(days=2),
    )

    with pytest.raises(ValueError, match="cannot start in the past"):
        create_leave_request(
            db=db,
            organization_id=10,
            actor_user_id=7,
            leave_data=leave_data,
        )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_create_leave_request_rejects_non_member():
    db = MagicMock()

    with (
        patch(
            "app.services.leave_service.require_organization_membership",
            side_effect=PermissionError("Not a member."),
        ),
        pytest.raises(PermissionError),
    ):
        create_leave_request(
            db=db,
            organization_id=10,
            actor_user_id=8,
            leave_data=valid_leave_data(),
        )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_create_leave_request_rolls_back_on_database_error():
    db = MagicMock()
    db.commit.side_effect = SQLAlchemyError("Database failure")

    approval_request = SimpleNamespace(id=50)

    with (
        patch(
            "app.services.leave_service.require_organization_membership"
        ),
        patch(
            "app.services.leave_service.create_approval_request",
            return_value=approval_request,
        ),
        patch(
            "app.services.leave_service.LeaveRequest"
        ),
        pytest.raises(SQLAlchemyError),
    ):
        create_leave_request(
            db=db,
            organization_id=10,
            actor_user_id=7,
            leave_data=valid_leave_data(),
        )

    db.rollback.assert_called_once()


def test_get_leave_request_success():
    db = MagicMock()
    expected_request = MagicMock(spec=LeaveRequest)
    db.scalar.return_value = expected_request

    with patch(
        "app.services.leave_service.require_organization_membership"
    ):
        result = get_leave_request(
            db=db,
            organization_id=10,
            actor_user_id=7,
            leave_request_id=20,
        )

    assert result is expected_request
    db.scalar.assert_called_once()


def test_get_leave_request_not_found():
    db = MagicMock()
    db.scalar.return_value = None

    with (
        patch(
            "app.services.leave_service.require_organization_membership"
        ),
        pytest.raises(LookupError, match="not found"),
    ):
        get_leave_request(
            db=db,
            organization_id=10,
            actor_user_id=7,
            leave_request_id=999,
        )


def test_list_leave_requests_success():
    db = MagicMock()
    expected_requests = [MagicMock(spec=LeaveRequest)]

    db.scalars.return_value.all.return_value = expected_requests

    with patch(
        "app.services.leave_service.require_organization_membership"
    ):
        result = list_leave_requests(
            db=db,
            organization_id=10,
            actor_user_id=7,
        )

    assert result == expected_requests
    db.scalars.assert_called_once()


def test_list_leave_requests_rejects_invalid_pagination():
    db = MagicMock()

    with pytest.raises(ValueError, match="Invalid pagination"):
        list_leave_requests(
            db=db,
            organization_id=10,
            actor_user_id=7,
            skip=-1,
            limit=20,
        )

    db.scalars.assert_not_called()
