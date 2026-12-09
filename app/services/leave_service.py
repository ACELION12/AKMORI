
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.leave_request import LeaveRequest
from app.models.approval_request import ApprovalRequest
from app.schemas.approval import ApprovalRequestCreate
from app.schemas.leave import LeaveRequestCreate
from app.services.approval_service import create_approval_request
from app.services.organization_membership_service import (
    require_organization_membership,
)


def _leave_request_response(
    leave_request: LeaveRequest,
    approval_status: str,
) -> dict:
    """Build a leave response including its linked approval status."""

    return {
        "id": leave_request.id,
        "approval_request_id": leave_request.approval_request_id,
        "approval_status": approval_status,
        "leave_type": leave_request.leave_type,
        "start_date": leave_request.start_date,
        "end_date": leave_request.end_date,
        "reason": leave_request.reason,
        "created_at": leave_request.created_at,
    }


def create_leave_request(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    leave_data: LeaveRequestCreate,
) -> dict:
    """Create a leave request and its approval request atomically."""

    today = date.today()

    if leave_data.start_date < today:
        raise ValueError("Leave requests cannot start in the past.")

    if leave_data.end_date < leave_data.start_date:
        raise ValueError("End date cannot be earlier than start date.")

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    try:
        approval_data = ApprovalRequestCreate(
            workflow_id=leave_data.workflow_id,
            title=f"Leave request: {leave_data.leave_type}",
            description=leave_data.reason,
        )

        approval_request = create_approval_request(
            db=db,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            request_data=approval_data,
            commit=False,
        )

        leave_request = LeaveRequest(
            approval_request_id=approval_request.id,
            leave_type=leave_data.leave_type,
            start_date=leave_data.start_date,
            end_date=leave_data.end_date,
            reason=leave_data.reason,
        )

        db.add(leave_request)
        db.commit()
        db.refresh(leave_request)

        return _leave_request_response(
            leave_request,
            approval_request.status,
        )

    except Exception:
        db.rollback()
        raise


def get_leave_request(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    leave_request_id: int,
) -> dict:
    """Retrieve a leave request and its approval status."""

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    result = db.execute(
        select(LeaveRequest, ApprovalRequest.status)
        .join(
            ApprovalRequest,
            LeaveRequest.approval_request_id == ApprovalRequest.id,
        )
        .where(
            LeaveRequest.id == leave_request_id,
            ApprovalRequest.organization_id == organization_id,
        )
    ).one_or_none()

    if result is None:
        raise LookupError("Leave request not found.")

    leave_request, approval_status = result

    return _leave_request_response(
        leave_request,
        approval_status,
    )


def list_leave_requests(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    skip: int = 0,
    limit: int = 20,
) -> list[dict]:
    """List leave requests with their linked approval statuses."""

    if skip < 0 or limit < 1 or limit > 100:
        raise ValueError("Invalid pagination values.")

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    results = db.execute(
        select(LeaveRequest, ApprovalRequest.status)
        .join(
            ApprovalRequest,
            LeaveRequest.approval_request_id == ApprovalRequest.id,
        )
        .where(ApprovalRequest.organization_id == organization_id)
        .order_by(LeaveRequest.created_at.desc())
        .offset(skip)
        .limit(limit)
    ).all()

    return [
        _leave_request_response(leave_request, approval_status)
        for leave_request, approval_status in results
    ]
