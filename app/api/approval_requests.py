
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.dependencies import get_db
from app.models.approval_request import (
    ApprovalAction,
    ApprovalRequest,
)
from app.models.user import User
from app.schemas.approval import (
    ApprovalDecisionCreate,
    ApprovalRequestCreate,
    ApprovalRequestResponse,
    DecisionPassportResponse,
)
from app.services.approval_service import (
    create_approval_request,
    decide_approval_request,
    get_decision_passport,
    list_approval_requests,
)


router = APIRouter(
    prefix="/organizations/{organization_id}/approval-requests",
    tags=["Approval Requests"],
    dependencies=[Depends(get_current_user)],
)


def _build_request_response(
    db: Session,
    approval_request: ApprovalRequest,
) -> dict:
    """Build an approval request response with its decision history."""

    actions = db.scalars(
        select(ApprovalAction)
        .where(
            ApprovalAction.request_id == approval_request.id,
        )
        .order_by(ApprovalAction.step_order)
    ).all()

    return {
        "id": approval_request.id,
        "organization_id": approval_request.organization_id,
        "workflow_id": approval_request.workflow_id,
        "workflow_version": approval_request.workflow_version,
        "requester_id": approval_request.requester_id,
        "title": approval_request.title,
        "description": approval_request.description,
        "status": approval_request.status,
        "current_step": approval_request.current_step,
        "submitted_at": approval_request.submitted_at,
        "completed_at": approval_request.completed_at,
        "resulting_task_id": approval_request.resulting_task_id,
        "actions": actions,
    }


@router.post(
    "/",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_approval_request_endpoint(
    organization_id: int,
    request_data: ApprovalRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        approval_request = create_approval_request(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
            request_data=request_data,
        )

        return _build_request_response(db, approval_request)

    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create approval request.",
        ) from exc


@router.get(
    "/",
    response_model=list[ApprovalRequestResponse],
)
def list_approval_requests_endpoint(
    organization_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        requests = list_approval_requests(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
            skip=skip,
            limit=limit,
        )

        return [
            _build_request_response(db, request)
            for request in requests
        ]

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve approval requests.",
        ) from exc


@router.post(
    "/{request_id}/decisions",
    response_model=ApprovalRequestResponse,
)
def decide_approval_request_endpoint(
    organization_id: int,
    request_id: int,
    decision_data: ApprovalDecisionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        approval_request = decide_approval_request(
            db=db,
            organization_id=organization_id,
            request_id=request_id,
            actor_user_id=current_user.id,
            decision_data=decision_data,
        )

        return _build_request_response(db, approval_request)

    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process approval decision.",
        ) from exc


@router.get(
    "/{request_id}/decision-passport",
    response_model=DecisionPassportResponse,
)
def get_decision_passport_endpoint(
    organization_id: int,
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return get_decision_passport(
            db=db,
            organization_id=organization_id,
            request_id=request_id,
            actor_user_id=current_user.id,
        )

    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve decision passport.",
        ) from exc
