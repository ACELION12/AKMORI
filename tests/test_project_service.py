from unittest.mock import MagicMock, patch

import pytest

from app.models.project import Project
from app.schemas.project import ProjectCreate
from app.services.project_service import (
    create_project,
    list_projects,
)


def test_create_project_success():
    db = MagicMock()

    project = Project(
        id=1,
        organization_id=10,
        name="AKMORI Development",
        description="Backend development",
        status="active",
        created_by=7,
    )

    with (
        patch(
            "app.services.project_service.Project",
            return_value=project,
        ),
        patch(
            "app.services.project_service.require_organization_roles"
        ) as mock_authorization,
    ):
        result = create_project(
            db=db,
            organization_id=10,
            actor_user_id=7,
            project_data=ProjectCreate(
                name="AKMORI Development",
                description="Backend development",
            ),
        )

    mock_authorization.assert_called_once_with(
        db=db,
        organization_id=10,
        user_id=7,
        allowed_roles={"owner", "admin"},
    )

    assert result is project
    db.add.assert_called_once_with(project)
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(project)


def test_create_project_rejects_unauthorized_user():
    db = MagicMock()

    with patch(
        "app.services.project_service.require_organization_roles",
        side_effect=PermissionError("Permission denied."),
    ):
        with pytest.raises(PermissionError):
            create_project(
                db=db,
                organization_id=10,
                actor_user_id=8,
                project_data=ProjectCreate(
                    name="Unauthorized Project",
                ),
            )

    db.add.assert_not_called()
    db.commit.assert_not_called()
def test_list_projects_returns_organization_projects():
    db = MagicMock()
    expected_projects = [
        Project(
            id=1,
            organization_id=10,
            name="Project A",
            status="active",
            created_by=7,
        ),
        Project(
            id=2,
            organization_id=10,
            name="Project B",
            status="active",
            created_by=7,
        ),
    ]

    db.scalars.return_value.all.return_value = expected_projects

    result = list_projects(
        db=db,
        organization_id=10,
        actor_user_id=7,
    )

    assert result == expected_projects

    statement = db.scalars.call_args.args[0]
    compiled = statement.compile(
        compile_kwargs={"literal_binds": True}
    )

    assert "projects.organization_id = 10" in str(compiled)


def test_list_projects_rejects_non_member():
    db = MagicMock()

    with patch(
        "app.services.project_service.require_organization_membership",
        side_effect=PermissionError("Not a member."),
    ):
        with pytest.raises(PermissionError):
            list_projects(
                db=db,
                organization_id=10,
                actor_user_id=8,
            )

    db.scalars.assert_not_called()