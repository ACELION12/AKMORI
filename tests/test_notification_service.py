
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.services.notification_service import (
    create_notification,
    list_notifications,
    get_unread_notification_count,
    mark_notification_as_read,
    mark_all_notifications_as_read,
)


def test_create_notification_success():
    db = MagicMock()
    notification = MagicMock()

    with patch(
        "app.services.notification_service.Notification",
        return_value=notification,
    ), patch(
        "app.services.notification_service.require_organization_membership",
    ):
        result = create_notification(
            db=db,
            organization_id=10,
            recipient_id=8,
            actor_id=7,
            event_type="approval_required",
            title="Approval required",
            message="A request requires your approval.",
            resource_type="approval_request",
            resource_id=20,
        )

    assert result is notification
    db.add.assert_called_once_with(notification)
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(notification)


def test_create_notification_with_commit_false():
    db = MagicMock()
    notification = MagicMock()

    with patch(
        "app.services.notification_service.Notification",
        return_value=notification,
    ), patch(
        "app.services.notification_service.require_organization_membership",
    ):
        result = create_notification(
            db=db,
            organization_id=10,
            recipient_id=8,
            actor_id=7,
            event_type="approval_required",
            title="Approval required",
            message="A request requires your approval.",
            resource_type="approval_request",
            resource_id=20,
            commit=False,
        )

    assert result is notification
    db.add.assert_called_once_with(notification)
    db.flush.assert_called_once()
    db.commit.assert_not_called()
    db.refresh.assert_not_called()


def test_create_notification_rejects_non_member():
    db = MagicMock()

    with patch(
        "app.services.notification_service.require_organization_membership",
        side_effect=PermissionError("Not a member."),
    ):
        with pytest.raises(PermissionError):
            create_notification(
                db=db,
                organization_id=10,
                recipient_id=99,
                actor_id=7,
                event_type="approval_required",
                title="Approval required",
                message="A request requires your approval.",
                resource_type="approval_request",
            )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_list_notifications_returns_user_notifications():
    db = MagicMock()
    expected = [MagicMock(), MagicMock()]
    db.scalars.return_value.all.return_value = expected

    with patch(
        "app.services.notification_service.require_organization_membership"
    ):
        result = list_notifications(
            db=db,
            organization_id=10,
            actor_user_id=7,
            skip=0,
            limit=20,
        )

    assert result == expected

    statement = db.scalars.call_args.args[0]
    compiled = str(
        statement.compile(compile_kwargs={"literal_binds": True})
    )

    assert "notifications.organization_id = 10" in compiled
    assert "notifications.recipient_id = 7" in compiled


def test_list_notifications_rejects_non_member():
    db = MagicMock()

    with patch(
        "app.services.notification_service.require_organization_membership",
        side_effect=PermissionError("Not a member."),
    ):
        with pytest.raises(PermissionError):
            list_notifications(
                db=db,
                organization_id=10,
                actor_user_id=99,
            )

    db.scalars.assert_not_called()


def test_get_unread_notification_count():
    db = MagicMock()
    db.scalar.return_value = 3

    with patch(
        "app.services.notification_service.require_organization_membership"
    ):
        result = get_unread_notification_count(
            db=db,
            organization_id=10,
            actor_user_id=7,
        )

    assert result == 3

    statement = db.scalar.call_args.args[0]
    compiled = str(
        statement.compile(compile_kwargs={"literal_binds": True})
    )

    assert "notifications.organization_id = 10" in compiled
    assert "notifications.recipient_id = 7" in compiled
    assert "notifications.is_read IS false" in compiled


def test_mark_notification_as_read():
    db = MagicMock()

    notification = SimpleNamespace(
        id=20,
        is_read=False,
        read_at=None,
    )

    db.scalar.return_value = notification

    with patch(
        "app.services.notification_service.require_organization_membership"
    ):
        result = mark_notification_as_read(
            db=db,
            organization_id=10,
            notification_id=20,
            actor_user_id=7,
        )

    assert result is notification
    assert notification.is_read is True
    assert notification.read_at is not None
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(notification)


def test_mark_notification_as_read_is_idempotent():
    db = MagicMock()

    notification = SimpleNamespace(
        id=20,
        is_read=True,
        read_at=datetime.now(timezone.utc),
    )

    db.scalar.return_value = notification

    with patch(
        "app.services.notification_service.require_organization_membership"
    ):
        result = mark_notification_as_read(
            db=db,
            organization_id=10,
            notification_id=20,
            actor_user_id=7,
        )

    assert result is notification
    db.commit.assert_not_called()


def test_mark_notification_as_read_rejects_other_users_notification():
    db = MagicMock()
    db.scalar.return_value = None

    with patch(
        "app.services.notification_service.require_organization_membership"
    ):
        with pytest.raises(LookupError):
            mark_notification_as_read(
                db=db,
                organization_id=10,
                notification_id=20,
                actor_user_id=8,
            )

    db.commit.assert_not_called()


def test_mark_all_notifications_as_read():
    db = MagicMock()
    db.execute.return_value.rowcount = 4

    with patch(
        "app.services.notification_service.require_organization_membership"
    ):
        result = mark_all_notifications_as_read(
            db=db,
            organization_id=10,
            actor_user_id=7,
        )

    assert result == 4
    db.execute.assert_called_once()
    db.commit.assert_called_once()


def test_mark_all_notifications_as_read_with_no_unread_notifications():
    db = MagicMock()
    db.execute.return_value.rowcount = 0

    with patch(
        "app.services.notification_service.require_organization_membership"
    ):
        result = mark_all_notifications_as_read(
            db=db,
            organization_id=10,
            actor_user_id=7,
        )

    assert result == 0
    db.commit.assert_called_once()
