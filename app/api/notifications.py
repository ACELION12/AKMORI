
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.dependencies import get_db
from app.models.user import User
from app.schemas.notification import (
    NotificationResponse,
    NotificationReadResponse,
    NotificationUnreadCountResponse,
    NotificationMarkAllReadResponse,
)
from app.services.notification_service import (
    list_notifications,
    get_unread_notification_count,
    mark_notification_as_read,
    mark_all_notifications_as_read,
)


router = APIRouter(
    prefix="/organizations/{organization_id}/notifications",
    tags=["Notifications"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/", response_model=list[NotificationResponse])
def list_notifications_endpoint(
    organization_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return list_notifications(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
            skip=skip,
            limit=limit,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve notifications.",
        ) from exc


@router.get(
    "/unread-count",
    response_model=NotificationUnreadCountResponse,
)
def unread_notification_count_endpoint(
    organization_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        count = get_unread_notification_count(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
        )
        return {"unread_count": count}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve unread notification count.",
        ) from exc


@router.patch(
    "/read-all",
    response_model=NotificationMarkAllReadResponse,
)
def mark_all_notifications_as_read_endpoint(
    organization_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        updated_count = mark_all_notifications_as_read(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
        )
        return {"updated_count": updated_count}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=500,
            detail="Unable to mark notifications as read.",
        ) from exc


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationReadResponse,
)
def mark_notification_as_read_endpoint(
    organization_id: int,
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return mark_notification_as_read(
            db=db,
            organization_id=organization_id,
            notification_id=notification_id,
            actor_user_id=current_user.id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=500,
            detail="Unable to mark notification as read.",
        ) from exc
