
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.notification import Notification
from app.services.organization_membership_service import (
    require_organization_membership,
)


def create_notification(
    db: Session,
    organization_id: int,
    recipient_id: int,
    actor_id: int | None,
    event_type: str,
    title: str,
    message: str,
    resource_type: str,
    resource_id: int | None = None,
    commit: bool = True,
) -> Notification:
    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=recipient_id,
    )

    notification = Notification(
        organization_id=organization_id,
        recipient_id=recipient_id,
        actor_id=actor_id,
        event_type=event_type,
        title=title,
        message=message,
        resource_type=resource_type,
        resource_id=resource_id,
    )

    try:
        db.add(notification)

        if commit:
            db.commit()
            db.refresh(notification)
        else:
            db.flush()

    except SQLAlchemyError:
        if commit:
            db.rollback()
        raise

    return notification


def list_notifications(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    skip: int = 0,
    limit: int = 20,
) -> list[Notification]:
    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    statement = (
        select(Notification)
        .where(
            Notification.organization_id == organization_id,
            Notification.recipient_id == actor_user_id,
        )
        .order_by(
            Notification.created_at.desc(),
            Notification.id.desc(),
        )
        .offset(skip)
        .limit(limit)
    )

    return list(db.scalars(statement).all())


def get_unread_notification_count(
    db: Session,
    organization_id: int,
    actor_user_id: int,
) -> int:
    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    statement = (
        select(func.count(Notification.id))
        .where(
            Notification.organization_id == organization_id,
            Notification.recipient_id == actor_user_id,
            Notification.is_read.is_(False),
        )
    )

    return db.scalar(statement) or 0


def mark_notification_as_read(
    db: Session,
    organization_id: int,
    notification_id: int,
    actor_user_id: int,
) -> Notification:
    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    statement = select(Notification).where(
        Notification.id == notification_id,
        Notification.organization_id == organization_id,
        Notification.recipient_id == actor_user_id,
    )

    notification = db.scalar(statement)

    if notification is None:
        raise LookupError("Notification not found.")

    if notification.is_read:
        return notification

    notification.is_read = True
    notification.read_at = datetime.now(timezone.utc)

    try:
        db.commit()
        db.refresh(notification)
    except SQLAlchemyError:
        db.rollback()
        raise

    return notification


def mark_all_notifications_as_read(
    db: Session,
    organization_id: int,
    actor_user_id: int,
) -> int:
    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    statement = (
        update(Notification)
        .where(
            Notification.organization_id == organization_id,
            Notification.recipient_id == actor_user_id,
            Notification.is_read.is_(False),
        )
        .values(
            is_read=True,
            read_at=datetime.now(timezone.utc),
        )
    )

    try:
        result = db.execute(statement)
        updated_count = result.rowcount or 0
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    return updated_count
