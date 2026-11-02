from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.project import Project
from app.services.organization_membership_service import (
    require_organization_roles,
    require_organization_membership,
)
from app.schemas.project import ProjectCreate


def create_project(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    project_data: ProjectCreate,
) -> Project:

    require_organization_roles(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
        allowed_roles={"owner", "admin"},
    )

    project = Project(
        organization_id=organization_id,
        name=project_data.name.strip(),
        description=project_data.description,
        status="active",
        created_by=actor_user_id,
    )

    try:
        db.add(project)
        db.commit()
        db.refresh(project)

    except SQLAlchemyError:
        db.rollback()
        raise

    return project
def list_projects(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    skip: int = 0,
    limit: int = 20,
) -> list[Project]:

    require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
    )

    statement = (
        select(Project)
        .where(Project.organization_id == organization_id)
        .order_by(Project.id)
        .offset(skip)
        .limit(limit)
    )

    return list(db.scalars(statement).all())