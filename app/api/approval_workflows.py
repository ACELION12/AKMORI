
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.dependencies import get_db
from app.models.approval_workflow import (
    ApprovalWorkflow,
    ApprovalWorkflowStep,
)
from app.models.approval_workflow_version_config import (
    ApprovalWorkflowVersionConfig,
)
from app.models.user import User
from app.schemas.approval import (
    ApprovalTaskConfig,
    ApprovalWorkflowCreate,
    ApprovalWorkflowResponse,
    ApprovalWorkflowUpdate,
)
from app.services.approval_service import (
    create_approval_workflow,
    list_approval_workflows,
    update_approval_workflow,
)


router = APIRouter(
    prefix="/organizations/{organization_id}/approval-workflows",
    tags=["Approval Workflows"],
    dependencies=[Depends(get_current_user)],
)


def _build_workflow_response(
    db: Session,
    workflow: ApprovalWorkflow,
) -> dict:
    """Return workflow details with current-version steps and task settings."""

    steps = db.scalars(
        select(ApprovalWorkflowStep)
        .where(
            ApprovalWorkflowStep.workflow_id == workflow.id,
            ApprovalWorkflowStep.version == workflow.current_version,
        )
        .order_by(ApprovalWorkflowStep.step_order)
    ).all()

    config = db.scalar(
        select(ApprovalWorkflowVersionConfig).where(
            ApprovalWorkflowVersionConfig.workflow_id == workflow.id,
            ApprovalWorkflowVersionConfig.version == workflow.current_version,
        )
    )

    if config is None:
        task_config = ApprovalTaskConfig()
    else:
        task_config = ApprovalTaskConfig(
            auto_create_task=config.auto_create_task,
            project_id=config.project_id,
            assigned_to=config.assigned_to,
            priority=config.priority,
            due_days=config.due_days,
        )

    return {
        "id": workflow.id,
        "organization_id": workflow.organization_id,
        "name": workflow.name,
        "description": workflow.description,
        "current_version": workflow.current_version,
        "is_active": workflow.is_active,
        "created_by": workflow.created_by,
        "created_at": workflow.created_at,
        "updated_at": workflow.updated_at,
        "steps": steps,
        "task_config": task_config,
    }


@router.post(
    "/",
    response_model=ApprovalWorkflowResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_approval_workflow_endpoint(
    organization_id: int,
    workflow_data: ApprovalWorkflowCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        workflow = create_approval_workflow(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
            workflow_data=workflow_data,
        )

        return _build_workflow_response(db, workflow)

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
            detail="Unable to create approval workflow.",
        ) from exc


@router.get(
    "/",
    response_model=list[ApprovalWorkflowResponse],
)
def list_approval_workflows_endpoint(
    organization_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        workflows = list_approval_workflows(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
            skip=skip,
            limit=limit,
        )

        return [
            _build_workflow_response(db, workflow)
            for workflow in workflows
        ]

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve approval workflows.",
        ) from exc


@router.patch(
    "/{workflow_id}",
    response_model=ApprovalWorkflowResponse,
)
def update_approval_workflow_endpoint(
    organization_id: int,
    workflow_id: int,
    workflow_data: ApprovalWorkflowUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        workflow = update_approval_workflow(
            db=db,
            organization_id=organization_id,
            workflow_id=workflow_id,
            actor_user_id=current_user.id,
            workflow_data=workflow_data,
        )

        return _build_workflow_response(db, workflow)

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
            detail="Unable to update approval workflow.",
        ) from exc
