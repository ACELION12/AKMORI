
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.schemas.task import TaskCreate, TaskUpdate
from app.services.organization_membership_service import (
    get_organization_membership,
    require_organization_membership,
    require_organization_roles,
)


def _get_project(
    db: Session,
    organization_id: int,
    project_id: int,
) -> Project:
    project = db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.organization_id == organization_id,
        )
    )

    if project is None:
        raise LookupError("Project not found in this organization.")

    return project


def _get_task(
    db: Session,
    organization_id: int,
    project_id: int,
    task_id: int,
) -> Task:
    task = db.scalar(
        select(Task)
        .join(Project, Task.project_id == Project.id)
        .where(
            Task.id == task_id,
            Task.project_id == project_id,
            Project.organization_id == organization_id,
        )
    )

    if task is None:
        raise LookupError("Task not found in this project.")

    return task


def _validate_assignee(
    db: Session,
    organization_id: int,
    assigned_to: int | None,
) -> None:
    if assigned_to is None:
        return

    user = db.get(User, assigned_to)

    if user is None or not user.is_active:
        raise ValueError("The selected assignee is not an active user.")

    membership = get_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=assigned_to,
    )

    if membership is None:
        raise ValueError(
            "The selected assignee is not a member of this organization."
        )


def create_task(
    db: Session,
    organization_id: int,
    project_id: int,
    actor_user_id: int,
    task_data: TaskCreate,
    commit: bool = True,
) -> Task:
    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    _get_project(db, organization_id, project_id)

    _validate_assignee(
        db,
        organization_id,
        task_data.assigned_to,
    )

    task = Task(
        project_id=project_id,
        title=task_data.title,
        description=task_data.description,
        assigned_to=task_data.assigned_to,
        created_by=actor_user_id,
        priority=task_data.priority,
        due_at=task_data.due_at,
        status="todo",
    )

    try:
        db.add(task)

        if commit:
            db.commit()
            db.refresh(task)
        else:
            db.flush()

    except SQLAlchemyError:
        if commit:
            db.rollback()
        raise

    return task


def list_tasks(
    db: Session,
    organization_id: int,
    project_id: int,
    actor_user_id: int,
    skip: int = 0,
    limit: int = 20,
) -> list[Task]:
    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    _get_project(db, organization_id, project_id)

    statement = (
        select(Task)
        .where(
            Task.project_id == project_id,
            Task.archived_at.is_(None),
        )
        .order_by(Task.id)
        .offset(skip)
        .limit(limit)
    )

    return list(db.scalars(statement).all())


def update_task(
    db: Session,
    organization_id: int,
    project_id: int,
    task_id: int,
    actor_user_id: int,
    task_data: TaskUpdate,
) -> Task:
    membership = require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    task = _get_task(
        db,
        organization_id,
        project_id,
        task_id,
    )

    # Archived tasks are historical records and cannot be modified.
    if task.archived_at is not None:
        raise ValueError("Archived tasks cannot be updated.")

    allowed = (
        membership.role in {"owner", "admin"}
        or task.created_by == actor_user_id
        or task.assigned_to == actor_user_id
    )

    if not allowed:
        raise PermissionError("You cannot update this task.")

    updates = task_data.model_dump(exclude_unset=True)

    if "assigned_to" in updates:
        _validate_assignee(
            db,
            organization_id,
            updates["assigned_to"],
        )

    for field, value in updates.items():
        setattr(task, field, value)

    try:
        db.commit()
        db.refresh(task)
    except SQLAlchemyError:
        db.rollback()
        raise

    return task


def archive_task(
    db: Session,
    organization_id: int,
    project_id: int,
    task_id: int,
    actor_user_id: int,
) -> Task:
    require_organization_roles(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
        allowed_roles={"owner", "admin"},
    )

    task = _get_task(
        db,
        organization_id,
        project_id,
        task_id,
    )

    if task.archived_at is not None:
        raise ValueError("This task is already archived.")

    task.archived_at = datetime.now(timezone.utc)

    try:
        db.commit()
        db.refresh(task)
    except SQLAlchemyError:
        db.rollback()
        raise

    return task
