
from datetime import datetime, timezone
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


def make_notification():
    timestamp = datetime(
        2026, 11, 6, 10, 0, tzinfo=timezone.utc
    )

    return SimpleNamespace(
        id=20,
        organization_id=10,
        recipient_id=7,
        actor_id=8,
        event_type="approval_required",
        title="Approval required",
        message="A request requires your approval.",
        resource_type="approval_request",
        resource_id=30,
        is_read=False,
        created_at=timestamp,
        read_at=None,
    )


def test_list_notifications(authenticated_user):
    notification = make_notification()

    with patch(
        "app.api.notifications.list_notifications",
        return_value=[notification],
    ) as mock_list:

        response = client.get(
            "/organizations/10/notifications/"
        )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == 20
    assert response.json()[0]["event_type"] == "approval_required"

    _, kwargs = mock_list.call_args

    assert kwargs["organization_id"] == 10
    assert kwargs["actor_user_id"] == 7


def test_list_notifications_with_pagination(authenticated_user):
    with patch(
        "app.api.notifications.list_notifications",
        return_value=[],
    ) as mock_list:

        response = client.get(
            "/organizations/10/notifications/?skip=5&limit=10"
        )

    assert response.status_code == 200

    _, kwargs = mock_list.call_args

    assert kwargs["skip"] == 5
    assert kwargs["limit"] == 10


def test_list_notifications_rejects_invalid_pagination(
    authenticated_user,
):
    with patch(
        "app.api.notifications.list_notifications"
    ) as mock_list:

        response = client.get(
            "/organizations/10/notifications/?skip=-1&limit=101"
        )

    assert response.status_code == 422
    mock_list.assert_not_called()


def test_list_notifications_rejects_non_member(authenticated_user):
    with patch(
        "app.api.notifications.list_notifications",
        side_effect=PermissionError("Not a member."),
    ):

        response = client.get(
            "/organizations/10/notifications/"
        )

    assert response.status_code == 403


def test_list_notifications_handles_database_error(
    authenticated_user,
):
    with patch(
        "app.api.notifications.list_notifications",
        side_effect=SQLAlchemyError("Database failure"),
    ):

        response = client.get(
            "/organizations/10/notifications/"
        )

    assert response.status_code == 500


def test_get_unread_notification_count(authenticated_user):
    with patch(
        "app.api.notifications.get_unread_notification_count",
        return_value=3,
    ) as mock_count:

        response = client.get(
            "/organizations/10/notifications/unread-count"
        )

    assert response.status_code == 200
    assert response.json()["unread_count"] == 3

    _, kwargs = mock_count.call_args

    assert kwargs["organization_id"] == 10
    assert kwargs["actor_user_id"] == 7


def test_get_unread_notification_count_rejects_non_member(
    authenticated_user,
):
    with patch(
        "app.api.notifications.get_unread_notification_count",
        side_effect=PermissionError("Not a member."),
    ):

        response = client.get(
            "/organizations/10/notifications/unread-count"
        )

    assert response.status_code == 403


def test_mark_notification_as_read(authenticated_user):
    notification = make_notification()
    notification.is_read = True
    notification.read_at = datetime.now(timezone.utc)

    with patch(
        "app.api.notifications.mark_notification_as_read",
        return_value=notification,
    ) as mock_mark:

        response = client.patch(
            "/organizations/10/notifications/20/read"
        )

    assert response.status_code == 200
    assert response.json()["id"] == 20
    assert response.json()["is_read"] is True

    _, kwargs = mock_mark.call_args

    assert kwargs["organization_id"] == 10
    assert kwargs["notification_id"] == 20
    assert kwargs["actor_user_id"] == 7


def test_mark_notification_as_read_returns_404(
    authenticated_user,
):
    with patch(
        "app.api.notifications.mark_notification_as_read",
        side_effect=LookupError("Notification not found."),
    ):

        response = client.patch(
            "/organizations/10/notifications/999/read"
        )

    assert response.status_code == 404


def test_mark_notification_as_read_rejects_non_member(
    authenticated_user,
):
    with patch(
        "app.api.notifications.mark_notification_as_read",
        side_effect=PermissionError("Not a member."),
    ):

        response = client.patch(
            "/organizations/10/notifications/20/read"
        )

    assert response.status_code == 403


def test_mark_all_notifications_as_read(authenticated_user):
    with patch(
        "app.api.notifications.mark_all_notifications_as_read",
        return_value=4,
    ) as mock_mark_all:

        response = client.patch(
            "/organizations/10/notifications/read-all"
        )

    assert response.status_code == 200
    assert response.json()["updated_count"] == 4

    _, kwargs = mock_mark_all.call_args

    assert kwargs["organization_id"] == 10
    assert kwargs["actor_user_id"] == 7


def test_mark_all_notifications_as_read_rejects_non_member(
    authenticated_user,
):
    with patch(
        "app.api.notifications.mark_all_notifications_as_read",
        side_effect=PermissionError("Not a member."),
    ):

        response = client.patch(
            "/organizations/10/notifications/read-all"
        )

    assert response.status_code == 403
