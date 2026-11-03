
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.dependencies import get_db
from app.models.user import User
from app.schemas.leave import LeaveRequestCreate, LeaveRequestResponse
from app.services.leave_service import (
    create_leave_request,
    get_leave_request,
    list_leave_requests,
)


router = APIRouter(
    prefix="/organizations/{organization_id}/leave-requests",
    tags=["Leave Management"],
    dependencies=[Depends(get_current_user)],
)


@router.post(
    "/",
    response_model=LeaveRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_leave_request_endpoint(
    organization_id: int,
    leave_data: LeaveRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return create_leave_request(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
            leave_data=leave_data,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=500,
            detail="Unable to create leave request.",
        ) from exc


@router.get("/", response_model=list[LeaveRequestResponse])
def list_leave_requests_endpoint(
    organization_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return list_leave_requests(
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
            detail="Unable to retrieve leave requests.",
        ) from exc


@router.get(
    "/{leave_request_id}",
    response_model=LeaveRequestResponse,
)
def get_leave_request_endpoint(
    organization_id: int,
    leave_request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return get_leave_request(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
            leave_request_id=leave_request_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve leave request.",
        ) from exc
