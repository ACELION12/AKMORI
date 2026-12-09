
from datetime import datetime, timedelta, timezone
from app.models.task import Task
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.models.approval_workflow import (
    ApprovalWorkflow,
    ApprovalWorkflowStep,
)
from app.models.approval_workflow_version_config import (
    ApprovalWorkflowVersionConfig,
)
from app.models.approval_request import (
    ApprovalAction,
    ApprovalRequest,
)
from app.models.project import Project
from app.models.user import User

from app.schemas.approval import (
    ApprovalWorkflowCreate,
    ApprovalWorkflowUpdate,
    ApprovalDecisionCreate,
    ApprovalRequestCreate,
    ApprovalTaskConfig,
    DecisionPassportResponse,
DecisionPassportPersonResponse,
DecisionPassportStepResponse,
DecisionPassportDecisionResponse,
DecisionPassportTaskResponse,
)
from app.schemas.task import TaskCreate

from app.services.task_service import create_task
from app.services.notification_service import create_notification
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
        raise LookupError(
            "Approval workflow not found in this organization."
        )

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


def _validate_task_config(
    db: Session,
    organization_id: int,
    task_config: ApprovalTaskConfig,
) -> None:
    """Validate project and assignee for automatic task creation."""

    if not task_config.auto_create_task:
        return

    project = db.scalar(
        select(Project).where(
            Project.id == task_config.project_id,
            Project.organization_id == organization_id,
        )
    )

    if project is None:
        raise ValueError(
            "The selected project does not belong to this organization."
        )

    if project.status != "active":
        raise ValueError(
            "Automatic tasks can only be created in active projects."
        )

    user = db.get(User, task_config.assigned_to)

    if user is None or not user.is_active:
        raise ValueError(
            "The selected task assignee is not an active user."
        )

    membership = get_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=task_config.assigned_to,
    )

    if membership is None:
        raise ValueError(
            "The selected task assignee is not a member "
            "of this organization."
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


def _create_version_config(
    db: Session,
    workflow_id: int,
    version: int,
    task_config: ApprovalTaskConfig,
) -> None:
    """Store task-generation settings for a workflow version."""

    config = ApprovalWorkflowVersionConfig(
        workflow_id=workflow_id,
        version=version,
        auto_create_task=task_config.auto_create_task,
        project_id=task_config.project_id,
        assigned_to=task_config.assigned_to,
        priority=task_config.priority,
        due_days=task_config.due_days,
    )

    db.add(config)


def _get_version_config(
    db: Session,
    workflow_id: int,
    version: int,
) -> ApprovalWorkflowVersionConfig | None:
    return db.scalar(
        select(ApprovalWorkflowVersionConfig).where(
            ApprovalWorkflowVersionConfig.workflow_id == workflow_id,
            ApprovalWorkflowVersionConfig.version == version,
        )
    )


def _config_to_schema(
    config: ApprovalWorkflowVersionConfig | None,
) -> ApprovalTaskConfig:
    """Convert a stored configuration into its validated schema."""

    if config is None:
        return ApprovalTaskConfig()

    return ApprovalTaskConfig(
        auto_create_task=config.auto_create_task,
        project_id=config.project_id,
        assigned_to=config.assigned_to,
        priority=config.priority,
        due_days=config.due_days,
    )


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

    _validate_task_config(
        db=db,
        organization_id=organization_id,
        task_config=workflow_data.task_config,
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

        _create_version_config(
            db=db,
            workflow_id=workflow.id,
            version=1,
            task_config=workflow_data.task_config,
        )

        db.commit()
        db.refresh(workflow)

    except Exception:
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

        fields_set = workflow_data.model_fields_set

        # Identify supplied versioned settings.
        new_steps = (
            workflow_data.steps
            if "steps" in fields_set
            else None
        )

        if "steps" in fields_set and new_steps is None:
            raise ValueError(
                "Approval steps cannot be null."
            )

        new_task_config = (
            workflow_data.task_config
            if "task_config" in fields_set
            else None
        )

        if "task_config" in fields_set and new_task_config is None:
            raise ValueError(
                "Task configuration cannot be null."
            )

        # Remove versioned fields from metadata updates.
        updates = workflow_data.model_dump(exclude_unset=True)
        updates.pop("steps", None)
        updates.pop("task_config", None)

        if new_steps is not None:
            _validate_approvers(
                db=db,
                organization_id=organization_id,
                steps=new_steps,
            )

        previous_version = workflow.current_version

        previous_config = _get_version_config(
            db=db,
            workflow_id=workflow.id,
            version=previous_version,
        )

        # Existing workflows without a configuration default to
        # automatic task creation disabled.
        effective_config = (
            new_task_config
            if new_task_config is not None
            else _config_to_schema(previous_config)
        )

        if new_task_config is not None:
            _validate_task_config(
                db=db,
                organization_id=organization_id,
                task_config=new_task_config,
            )

        # Apply ordinary workflow metadata changes.
        for field, value in updates.items():
            setattr(workflow, field, value)

        # A change to approval steps OR task settings creates
        # a new immutable workflow version.
        version_changed = (
            new_steps is not None
            or new_task_config is not None
        )

        if version_changed:
            old_steps = None

            if new_steps is None:
                old_steps = list(
                    db.scalars(
                        select(ApprovalWorkflowStep)
                        .where(
                            ApprovalWorkflowStep.workflow_id == workflow.id,
                            ApprovalWorkflowStep.version == previous_version,
                        )
                        .order_by(ApprovalWorkflowStep.step_order)
                    ).all()
                )

            workflow.current_version += 1
            new_version = workflow.current_version

            _create_workflow_steps(
                db=db,
                workflow_id=workflow.id,
                version=new_version,
                steps=(
                    new_steps
                    if new_steps is not None
                    else old_steps
                ),
            )

            _create_version_config(
                db=db,
                workflow_id=workflow.id,
                version=new_version,
                task_config=effective_config,
            )

        db.commit()
        db.refresh(workflow)

    except Exception:
        db.rollback()
        raise

    return workflow



def create_approval_request(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    request_data: ApprovalRequestCreate,
    commit: bool = True,
) -> ApprovalRequest:
    """Submit a request using the workflow's current version."""

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    try:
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
        db.flush()

        # Notify the first assigned approver.
        create_notification(
            db=db,
            organization_id=organization_id,
            recipient_id=first_step.approver_user_id,
            actor_id=actor_user_id,
            event_type="approval_submitted",
            title="New approval request",
            message=(
                f'"{approval_request.title}" has been submitted '
                "and requires your approval."
            ),
            resource_type="approval_request",
            resource_id=approval_request.id,
            commit=False,
        )

        if commit:
            db.commit()
            db.refresh(approval_request)

    except Exception:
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

        # Find the approver assigned to the current workflow step.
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

        # CASE 1: Request rejected.
        if decision_data.decision == "reject":
            approval_request.status = "rejected"
            approval_request.completed_at = datetime.now(timezone.utc)

            create_notification(
                db=db,
                organization_id=organization_id,
                recipient_id=approval_request.requester_id,
                actor_id=actor_user_id,
                event_type="approval_rejected",
                title="Approval request rejected",
                message=(
                    f'"{approval_request.title}" has been rejected.'
                ),
                resource_type="approval_request",
                resource_id=approval_request.id,
                commit=False,
            )

        else:
            # Check whether another step exists in the same version.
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

            # CASE 2: Another approver must act.
            if next_step is not None:
                approval_request.current_step += 1

                create_notification(
                    db=db,
                    organization_id=organization_id,
                    recipient_id=next_step.approver_user_id,
                    actor_id=actor_user_id,
                    event_type="approval_required",
                    title="Approval required",
                    message=(
                        f'"{approval_request.title}" is awaiting '
                        "your approval."
                    ),
                    resource_type="approval_request",
                    resource_id=approval_request.id,
                    commit=False,
                )

            else:
                # CASE 3: Final approval.
                approval_request.status = "approved"
                approval_request.completed_at = datetime.now(timezone.utc)

                # Notify the original requester.
                create_notification(
                    db=db,
                    organization_id=organization_id,
                    recipient_id=approval_request.requester_id,
                    actor_id=actor_user_id,
                    event_type="approval_approved",
                    title="Approval request approved",
                    message=(
                        f'"{approval_request.title}" has been approved.'
                    ),
                    resource_type="approval_request",
                    resource_id=approval_request.id,
                    commit=False,
                )

                # Retrieve settings from the exact workflow version
                # used when the request was submitted.
                config = _get_version_config(
                    db=db,
                    workflow_id=approval_request.workflow_id,
                    version=approval_request.workflow_version,
                )

                task_config = _config_to_schema(config)

                if task_config.auto_create_task:
                    now = datetime.now(timezone.utc)

                    due_at = (
                        now + timedelta(days=task_config.due_days)
                        if task_config.due_days is not None
                        else None
                    )

                    generated_task = create_task(
                        db=db,
                        organization_id=organization_id,
                        project_id=task_config.project_id,
                        actor_user_id=actor_user_id,
                        task_data=TaskCreate(
                            title=approval_request.title,
                            description=approval_request.description,
                            assigned_to=task_config.assigned_to,
                            priority=task_config.priority,
                            due_at=due_at,
                        ),
                        commit=False,
                    )

                    approval_request.resulting_task_id = generated_task.id

                    # Notify requester and task assignee.
                    # A set prevents duplicate notifications when
                    # both recipients are the same person.
                    task_recipients = {
                        approval_request.requester_id,
                    }

                    if generated_task.assigned_to is not None:
                        task_recipients.add(
                            generated_task.assigned_to
                        )

                    for recipient_id in task_recipients:
                        create_notification(
                            db=db,
                            organization_id=organization_id,
                            recipient_id=recipient_id,
                            actor_id=actor_user_id,
                            event_type="task_created",
                            title="Task created from approval",
                            message=(
                                f'A task has been created from '
                                f'"{approval_request.title}".'
                            ),
                            resource_type="task",
                            resource_id=generated_task.id,
                            commit=False,
                        )

        # Commit the decision, request status, task and notifications
        # together. Any failure rolls back the complete transaction.
        db.commit()
        db.refresh(approval_request)

    except Exception:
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
    """List requests visible to the requester, approver or owner."""

    # 1. Verify organization membership and retrieve the actor's role.
    membership = require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    # 2. Start with requests belonging to this organization.
    statement = select(ApprovalRequest).where(
        ApprovalRequest.organization_id == organization_id,
    )

    # 3. Owners can view every request in their organization.
    if membership.role not in {"owner","admin"}:

        # Check whether the actor is assigned to any step
        # in the exact workflow version used by the request.
        assigned_approver = (
            select(ApprovalWorkflowStep.workflow_id)
            .where(
                ApprovalWorkflowStep.workflow_id
                == ApprovalRequest.workflow_id,
                ApprovalWorkflowStep.version
                == ApprovalRequest.workflow_version,
                ApprovalWorkflowStep.approver_user_id
                == actor_user_id,
            )
            .exists()
        )

        # Requesters can see their own requests.
        # Approvers can see requests assigned to them.
        statement = statement.where(
            (
                ApprovalRequest.requester_id == actor_user_id
            )
            | assigned_approver
        )

    # 4. Apply ordering and pagination.
    statement = (
        statement
        .order_by(ApprovalRequest.submitted_at.desc())
        .offset(skip)
        .limit(limit)
    )

    # 5. Return the matching requests.
    return list(db.scalars(statement).all())
def get_decision_passport(
    db: Session,
    organization_id: int,
    request_id: int,
    actor_user_id: int,
) -> DecisionPassportResponse:
    """Build a read-only Decision Passport for an authorized member."""

    # 1. Verify organization membership and retrieve the actor's role.
    membership = require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    # 2. Retrieve the request within the specified organization.
    approval_request = db.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.id == request_id,
            ApprovalRequest.organization_id == organization_id,
        )
    )

    if approval_request is None:
        raise LookupError(
            "Approval request not found in this organization."
        )

    # 3. Retrieve its workflow.
    workflow = _get_workflow(
        db=db,
        organization_id=organization_id,
        workflow_id=approval_request.workflow_id,
    )

    # 4. Retrieve the exact workflow version used by this request.
    workflow_steps = db.scalars(
        select(ApprovalWorkflowStep)
        .where(
            ApprovalWorkflowStep.workflow_id == approval_request.workflow_id,
            ApprovalWorkflowStep.version == approval_request.workflow_version,
        )
        .order_by(ApprovalWorkflowStep.step_order)
    ).all()

    # 5. Enforce Decision Passport visibility.
    # Owners can view all requests.
    # Requesters and assigned approvers can view relevant requests.
    if membership.role != "owner":
        is_requester = (
            approval_request.requester_id == actor_user_id
        )

        is_assigned_approver = any(
            step.approver_user_id == actor_user_id
            for step in workflow_steps
        )

        if not is_requester and not is_assigned_approver:
            raise PermissionError(
                "You are not authorized to view this decision passport."
            )

    # 6. Retrieve the decision history.
    actions = db.scalars(
        select(ApprovalAction)
        .where(
            ApprovalAction.request_id == approval_request.id,
        )
        .order_by(ApprovalAction.step_order)
    ).all()

    # 7. Retrieve the task configuration for the original version.
    version_config = _get_version_config(
        db=db,
        workflow_id=approval_request.workflow_id,
        version=approval_request.workflow_version,
    )

    task_config = _config_to_schema(version_config)

    # 8. Retrieve the requester and all relevant approver identities.
    relevant_user_ids = {
        approval_request.requester_id,
        *[step.approver_user_id for step in workflow_steps],
        *[action.approver_user_id for action in actions],
    }

    if approval_request.resulting_task_id is not None:
        task_record = db.execute(
            select(Task, Project.name)
            .join(Project, Project.id == Task.project_id)
            .where(
                Task.id == approval_request.resulting_task_id,
                Project.organization_id == organization_id,
            )
        ).first()

        if task_record is not None:
            generated_task, project_name = task_record

            if generated_task.assigned_to is not None:
                relevant_user_ids.add(generated_task.assigned_to)
        else:
            generated_task = None
            project_name = None
    else:
        generated_task = None
        project_name = None

    users = db.scalars(
        select(User).where(
            User.id.in_(relevant_user_ids)
        )
    ).all()

    user_map = {
        user.id: user
        for user in users
    }

    requester = user_map.get(approval_request.requester_id)

    if requester is None:
        raise LookupError(
            "The approval request's requester could not be found."
        )

    # 9. Build the configured approval route.
    passport_steps = []

    for step in workflow_steps:
        approver = user_map.get(step.approver_user_id)

        if approver is None:
            raise LookupError(
                f"Approver for workflow step {step.step_order} "
                "could not be found."
            )

        passport_steps.append(
            DecisionPassportStepResponse(
                step_order=step.step_order,
                name=step.name,
                approver_user_id=approver.id,
                approver_name=approver.full_name,
            )
        )

    # 10. Build the actual decision history.
    passport_decisions = []

    for action in actions:
        approver = user_map.get(action.approver_user_id)

        if approver is None:
            raise LookupError(
                f"Approver for decision step {action.step_order} "
                "could not be found."
            )

        passport_decisions.append(
            DecisionPassportDecisionResponse(
                id=action.id,
                step_order=action.step_order,
                approver_user_id=approver.id,
                approver_name=approver.full_name,
                decision=action.decision,
                comments=action.comments,
                signature_attestation=action.signature_attestation,
                decided_at=action.decided_at,
            )
        )

    # 11. Build the resulting task details, if one exists.
    passport_task = None

    if generated_task is not None:
        assignee = (
            user_map.get(generated_task.assigned_to)
            if generated_task.assigned_to is not None
            else None
        )

        passport_task = DecisionPassportTaskResponse(
            id=generated_task.id,
            project_id=generated_task.project_id,
            project_name=project_name,
            title=generated_task.title,
            description=generated_task.description,
            assigned_to=generated_task.assigned_to,
            assignee_name=assignee.full_name if assignee else None,
            created_by=generated_task.created_by,
            status=generated_task.status,
            priority=generated_task.priority,
            due_at=generated_task.due_at,
            created_at=generated_task.created_at,
        )

    # 12. Return the assembled Decision Passport.
    return DecisionPassportResponse(
        request_id=approval_request.id,
        organization_id=approval_request.organization_id,
        title=approval_request.title,
        description=approval_request.description,
        status=approval_request.status,
        current_step=approval_request.current_step,
        submitted_at=approval_request.submitted_at,
        completed_at=approval_request.completed_at,
        requester=DecisionPassportPersonResponse(
            id=requester.id,
            full_name=requester.full_name,
            email=requester.email,
        ),
        workflow_id=workflow.id,
        workflow_name=workflow.name,
        workflow_version=approval_request.workflow_version,
        workflow_steps=passport_steps,
        decisions=passport_decisions,
        task_config=task_config,
        resulting_task=passport_task,
    )
