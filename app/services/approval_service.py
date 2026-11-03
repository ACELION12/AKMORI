
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.approval_workflow import (
    ApprovalWorkflow,
    ApprovalWorkflowStep,
)
from app.models.user import User

from app.models.approval_request import (
    ApprovalAction,
    ApprovalRequest,
)

from app.schemas.approval import (
    ApprovalWorkflowCreate,
    ApprovalWorkflowUpdate,
    ApprovalDecisionCreate,
    ApprovalRequestCreate,
)

from app.services.organization_membership_service import (
    get_organization_membership,
    require_organization_membership,
    require_organization_roles,
)


def _get_workflow(
    db: Session,
    organization_id: int,
    workflow_id: int,
) -> ApprovalWorkflow:
    workflow = db.scalar(
        select(ApprovalWorkflow).where(
            ApprovalWorkflow.id == workflow_id,
            ApprovalWorkflow.organization_id == organization_id,
        )
    )

    if workflow is None:
        raise LookupError("Approval workflow not found in this organization.")

    return workflow


def _validate_approvers(
    db: Session,
    organization_id: int,
    steps,
) -> None:
    """Ensure every assigned approver is an active organization member."""

    for step in steps:
        user = db.get(User, step.approver_user_id)

        if user is None or not user.is_active:
            raise ValueError(
                f"Approver user {step.approver_user_id} "
                "is not an active user."
            )

        membership = get_organization_membership(
            db=db,
            organization_id=organization_id,
            user_id=step.approver_user_id,
        )

        if membership is None:
            raise ValueError(
                f"Approver user {step.approver_user_id} "
                "is not a member of this organization."
            )


def _create_workflow_steps(
    db: Session,
    workflow_id: int,
    version: int,
    steps,
) -> None:
    """Create ordered steps for a specific workflow version."""

    for position, step in enumerate(steps, start=1):
        workflow_step = ApprovalWorkflowStep(
            workflow_id=workflow_id,
            version=version,
            step_order=position,
            approver_user_id=step.approver_user_id,
            name=step.name,
        )

        db.add(workflow_step)


def create_approval_workflow(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    workflow_data: ApprovalWorkflowCreate,
) -> ApprovalWorkflow:

    require_organization_roles(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
        allowed_roles={"owner", "admin"},
    )

    _validate_approvers(
        db=db,
        organization_id=organization_id,
        steps=workflow_data.steps,
    )

    workflow = ApprovalWorkflow(
        organization_id=organization_id,
        name=workflow_data.name,
        description=workflow_data.description,
        current_version=1,
        is_active=True,
        created_by=actor_user_id,
    )

    try:
        db.add(workflow)
        db.flush()

        _create_workflow_steps(
            db=db,
            workflow_id=workflow.id,
            version=1,
            steps=workflow_data.steps,
        )

        db.commit()
        db.refresh(workflow)

    except SQLAlchemyError:
        db.rollback()
        raise

    return workflow


def list_approval_workflows(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    skip: int = 0,
    limit: int = 20,
) -> list[ApprovalWorkflow]:

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    statement = (
        select(ApprovalWorkflow)
        .where(
            ApprovalWorkflow.organization_id == organization_id,
        )
        .order_by(ApprovalWorkflow.id)
        .offset(skip)
        .limit(limit)
    )

    return list(db.scalars(statement).all())


def update_approval_workflow(
    db: Session,
    organization_id: int,
    workflow_id: int,
    actor_user_id: int,
    workflow_data: ApprovalWorkflowUpdate,
) -> ApprovalWorkflow:

    require_organization_roles(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
        allowed_roles={"owner", "admin"},
    )

    try:
        # Lock the workflow to prevent concurrent version updates.
        workflow = db.scalar(
            select(ApprovalWorkflow)
            .where(
                ApprovalWorkflow.id == workflow_id,
                ApprovalWorkflow.organization_id == organization_id,
            )
            .with_for_update()
        )

        if workflow is None:
            raise LookupError(
                "Approval workflow not found in this organization."
            )

        # Extract metadata as dictionaries.
        updates = workflow_data.model_dump(exclude_unset=True)

        # Preserve the original Pydantic step objects.
        new_steps = (
            workflow_data.steps
            if "steps" in workflow_data.model_fields_set
            else None
        )

        # Remove steps from metadata updates.
        updates.pop("steps", None)

        if new_steps is not None:
            _validate_approvers(
                db=db,
                organization_id=organization_id,
                steps=new_steps,
            )

        # Update workflow metadata.
        for field, value in updates.items():
            setattr(workflow, field, value)

        # Only a change to approval steps creates a new version.
        if new_steps is not None:
            workflow.current_version += 1

            _create_workflow_steps(
                db=db,
                workflow_id=workflow.id,
                version=workflow.current_version,
                steps=new_steps,
            )

        db.commit()
        db.refresh(workflow)

    except SQLAlchemyError:
        db.rollback()
        raise

    return workflow


def create_approval_request(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    request_data: ApprovalRequestCreate,
) -> ApprovalRequest:
    """Submit a request using the workflow's current version."""

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    try:
        # Lock the workflow so its version cannot change
        # while this request is being submitted.
        workflow = db.scalar(
            select(ApprovalWorkflow)
            .where(
                ApprovalWorkflow.id == request_data.workflow_id,
                ApprovalWorkflow.organization_id == organization_id,
            )
            .with_for_update()
        )

        if workflow is None:
            raise LookupError(
                "Approval workflow not found in this organization."
            )

        if not workflow.is_active:
            raise ValueError("This approval workflow is inactive.")

        # Verify that the current workflow version has a first step.
        first_step = db.scalar(
            select(ApprovalWorkflowStep).where(
                ApprovalWorkflowStep.workflow_id == workflow.id,
                ApprovalWorkflowStep.version == workflow.current_version,
                ApprovalWorkflowStep.step_order == 1,
            )
        )

        if first_step is None:
            raise ValueError(
                "The current workflow version has no valid approval steps."
            )

        approval_request = ApprovalRequest(
            organization_id=organization_id,
            workflow_id=workflow.id,
            workflow_version=workflow.current_version,
            requester_id=actor_user_id,
            title=request_data.title,
            description=request_data.description,
            status="pending",
            current_step=1,
        )

        db.add(approval_request)
        db.commit()
        db.refresh(approval_request)

    except SQLAlchemyError:
        db.rollback()
        raise

    return approval_request


def decide_approval_request(
    db: Session,
    organization_id: int,
    request_id: int,
    actor_user_id: int,
    decision_data: ApprovalDecisionCreate,
) -> ApprovalRequest:
    """Record an authorized decision and advance the approval request."""

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    try:
        # Lock the request to prevent concurrent decisions.
        approval_request = db.scalar(
            select(ApprovalRequest)
            .where(
                ApprovalRequest.id == request_id,
                ApprovalRequest.organization_id == organization_id,
            )
            .with_for_update()
        )

        if approval_request is None:
            raise LookupError(
                "Approval request not found in this organization."
            )

        if approval_request.status != "pending":
            raise ValueError(
                "This approval request is no longer pending."
            )

        # Find the approver assigned to the current step
        # in the exact workflow version used by this request.
        current_step = db.scalar(
            select(ApprovalWorkflowStep).where(
                ApprovalWorkflowStep.workflow_id
                == approval_request.workflow_id,
                ApprovalWorkflowStep.version
                == approval_request.workflow_version,
                ApprovalWorkflowStep.step_order
                == approval_request.current_step,
            )
        )

        if current_step is None:
            raise RuntimeError(
                "The current approval step could not be found."
            )

        if current_step.approver_user_id != actor_user_id:
            raise PermissionError(
                "You are not authorized to decide this approval step."
            )

        # Record the authenticated approver's explicit attestation.
        action = ApprovalAction(
            request_id=approval_request.id,
            step_order=approval_request.current_step,
            approver_user_id=actor_user_id,
            decision=decision_data.decision,
            comments=decision_data.comments,
            signature_attestation=decision_data.signature_attestation,
        )

        db.add(action)

        if decision_data.decision == "reject":
            approval_request.status = "rejected"
            approval_request.completed_at = datetime.now(timezone.utc)

        else:
            # Check whether another step exists in this same version.
            next_step = db.scalar(
                select(ApprovalWorkflowStep).where(
                    ApprovalWorkflowStep.workflow_id
                    == approval_request.workflow_id,
                    ApprovalWorkflowStep.version
                    == approval_request.workflow_version,
                    ApprovalWorkflowStep.step_order
                    == approval_request.current_step + 1,
                )
            )

            if next_step is None:
                approval_request.status = "approved"
                approval_request.completed_at = datetime.now(timezone.utc)

            else:
                approval_request.current_step += 1

        db.commit()
        db.refresh(approval_request)

    except SQLAlchemyError:
        db.rollback()
        raise

    return approval_request


def list_approval_requests(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    skip: int = 0,
    limit: int = 20,
) -> list[ApprovalRequest]:
    """List approval requests belonging to an organization."""

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    statement = (
        select(ApprovalRequest)
        .where(
            ApprovalRequest.organization_id == organization_id,
        )
        .order_by(ApprovalRequest.submitted_at.desc())
        .offset(skip)
        .limit(limit)
    )

    return list(db.scalars(statement).all())
