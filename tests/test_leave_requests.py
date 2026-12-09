
from datetime import date, timedelta, datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import get_current_user
from app.db.dependencies import get_db
from app.main import app


client = TestClient(app)


@pytest.fixture(autouse=True)
def override_database_dependency():
    previous_overrides = app.dependency_overrides.copy()

    def override_get_db():
        yield MagicMock()

    app.dependency_overrides[get_db] = override_get_db

    yield

    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous_overrides)


@pytest.fixture
def authenticated_user():
    previous_overrides = app.dependency_overrides.copy()

    app.dependency_overrides[get_current_user] = lambda: MagicMock(
        id=7,
        is_active=True,
    )

    yield

    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous_overrides)


def make_leave_request():
    return SimpleNamespace(
        id=20,
        approval_request_id=50,
        approval_status="pending",
        leave_type="annual",
        start_date=date.today() + timedelta(days=2),
        end_date=date.today() + timedelta(days=4),
        reason="Family vacation",
        created_at=datetime.now(timezone.utc),
    )


def test_create_leave_request(authenticated_user):
    leave_request = make_leave_request()

    with patch(
        "app.api.leave_requests.create_leave_request",
        return_value=leave_request,
    ) as mock_create:
        response = client.post(
            "/organizations/10/leave-requests/",
            json={
                "workflow_id": 5,
                "leave_type": "annual",
                "start_date": leave_request.start_date.isoformat(),
                "end_date": leave_request.end_date.isoformat(),
                "reason": "Family vacation",
            },
        )

    assert response.status_code == 201
    assert response.json()["id"] == 20
    assert response.json()["approval_request_id"] == 50
    assert response.json()["leave_type"] == "annual"

    mock_create.assert_called_once()
    _, kwargs = mock_create.call_args

    assert kwargs["organization_id"] == 10
    assert kwargs["actor_user_id"] == 7


def test_create_leave_request_rejects_invalid_input(authenticated_user):
    with patch(
        "app.api.leave_requests.create_leave_request"
    ) as mock_create:
        response = client.post(
            "/organizations/10/leave-requests/",
            json={
                "workflow_id": 5,
                "leave_type": "vacation",
                "start_date": "2026-11-10",
                "end_date": "2026-11-12",
            },
        )

    assert response.status_code == 422
    mock_create.assert_not_called()


def test_create_leave_request_rejects_past_date(authenticated_user):
    yesterday = date.today() - timedelta(days=1)

    with patch(
        "app.api.leave_requests.create_leave_request",
        side_effect=ValueError(
            "Leave requests cannot start in the past."
        ),
    ) as mock_create:
        response = client.post(
            "/organizations/10/leave-requests/",
            json={
                "workflow_id": 5,
                "leave_type": "annual",
                "start_date": yesterday.isoformat(),
                "end_date": date.today().isoformat(),
            },
        )

    assert response.status_code == 400
    assert "past" in response.json()["detail"].lower()
    mock_create.assert_called_once()

def test_create_leave_request_rejects_non_member(authenticated_user):
    with patch(
        "app.api.leave_requests.create_leave_request",
        side_effect=PermissionError("Not a member."),
    ):
        response = client.post(
            "/organizations/10/leave-requests/",
            json={
                "workflow_id": 5,
                "leave_type": "annual",
                "start_date": (date.today() + timedelta(days=2)).isoformat(),
                "end_date": (date.today() + timedelta(days=4)).isoformat(),
            },
        )

    assert response.status_code == 403


def test_create_leave_request_handles_database_error(authenticated_user):
    with patch(
        "app.api.leave_requests.create_leave_request",
        side_effect=SQLAlchemyError("Database failure"),
    ):
        response = client.post(
            "/organizations/10/leave-requests/",
            json={
                "workflow_id": 5,
                "leave_type": "annual",
                "start_date": (date.today() + timedelta(days=2)).isoformat(),
                "end_date": (date.today() + timedelta(days=4)).isoformat(),
            },
        )

    assert response.status_code == 500
    assert response.json()["detail"] == "Unable to create leave request."


def test_list_leave_requests(authenticated_user):
    leave_request = make_leave_request()

    with patch(
        "app.api.leave_requests.list_leave_requests",
        return_value=[leave_request],
    ) as mock_list:
        response = client.get(
            "/organizations/10/leave-requests/"
        )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["leave_type"] == "annual"

    mock_list.assert_called_once()
    _, kwargs = mock_list.call_args

    assert kwargs["organization_id"] == 10
    assert kwargs["actor_user_id"] == 7


def test_list_leave_requests_rejects_invalid_pagination(authenticated_user):
    with patch(
        "app.api.leave_requests.list_leave_requests"
    ) as mock_list:
        response = client.get(
            "/organizations/10/leave-requests/?skip=-1&limit=101"
        )

    assert response.status_code == 422
    mock_list.assert_not_called()


def test_get_leave_request(authenticated_user):
    leave_request = make_leave_request()

    with patch(
        "app.api.leave_requests.get_leave_request",
        return_value=leave_request,
    ) as mock_get:
        response = client.get(
            "/organizations/10/leave-requests/20"
        )

    assert response.status_code == 200
    assert response.json()["id"] == 20
    assert response.json()["approval_request_id"] == 50

    mock_get.assert_called_once()
    _, kwargs = mock_get.call_args

    assert kwargs["organization_id"] == 10
    assert kwargs["leave_request_id"] == 20
    assert kwargs["actor_user_id"] == 7


def test_get_leave_request_rejects_missing_request(authenticated_user):
    with patch(
        "app.api.leave_requests.get_leave_request",
        side_effect=LookupError("Leave request not found."),
    ):
        response = client.get(
            "/organizations/10/leave-requests/999"
        )

    assert response.status_code == 404


def test_get_leave_request_rejects_non_member(authenticated_user):
    with patch(
        "app.api.leave_requests.get_leave_request",
        side_effect=PermissionError("Not a member."),
    ):
        response = client.get(
            "/organizations/10/leave-requests/20"
        )

    assert response.status_code == 403


def test_leave_requests_require_authentication():
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides.pop(get_current_user, None)

    try:
        with patch(
            "app.api.dependencies.get_current_user",
            side_effect=Exception("Should not be called directly"),
        ):
            response = client.get(
                "/organizations/10/leave-requests/"
            )

        assert response.status_code == 401
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
