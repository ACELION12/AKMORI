
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.leave_request import LeaveRequest
from app.models.approval_request import ApprovalRequest
from app.schemas.approval import ApprovalRequestCreate
from app.schemas.leave import LeaveRequestCreate
from app.services.approval_service import create_approval_request
from app.services.organization_membership_service import (
    require_organization_membership,
)


def create_leave_request(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    leave_data: LeaveRequestCreate,
) -> LeaveRequest:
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

        return leave_request

    except Exception:
        db.rollback()
        raise


def get_leave_request(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    leave_request_id: int,
) -> LeaveRequest:
    """Retrieve a leave request belonging to the user's organization."""

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    result = db.scalar(
        select(LeaveRequest)
        .join(
            ApprovalRequest,
            LeaveRequest.approval_request_id == ApprovalRequest.id,
        )
        .where(
            LeaveRequest.id == leave_request_id,
            ApprovalRequest.organization_id == organization_id,
        )
    )

    if result is None:
        raise LookupError("Leave request not found.")

    return result


def list_leave_requests(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    skip: int = 0,
    limit: int = 20,
) -> list[LeaveRequest]:
    """List leave requests belonging to the user's organization."""

    if skip < 0 or limit < 1 or limit > 100:
        raise ValueError("Invalid pagination values.")

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    return list(
        db.scalars(
            select(LeaveRequest)
            .join(
                ApprovalRequest,
                LeaveRequest.approval_request_id == ApprovalRequest.id,
            )
            .where(ApprovalRequest.organization_id == organization_id)
            .order_by(LeaveRequest.created_at.desc())
            .offset(skip)
            .limit(limit)
        ).all()
    )
