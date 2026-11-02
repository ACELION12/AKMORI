from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import get_current_user
from app.db.dependencies import get_db
from app.main import app


client = TestClient(app)


@pytest.fixture(autouse=True)
def override_database_dependency():
    previous_overrides = app.dependency_overrides.copy()

    def override_get_db():
        yield MagicMock()

    app.dependency_overrides[get_db] = override_get_db

    yield

    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous_overrides)


@pytest.fixture
def authenticated_user():
    previous_overrides = app.dependency_overrides.copy()

    app.dependency_overrides[get_current_user] = lambda: MagicMock(
        id=1,
        is_active=True,
    )

    yield

    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous_overrides)
def test_create_project(authenticated_user):
    project = SimpleNamespace(
        id=1,
        organization_id=10,
        name="AKMORI Development",
        description="Backend development",
        status="active",
        created_by=1,
        created_at=datetime(
            2026, 10, 31, 10, 0, tzinfo=timezone.utc
        ),
        updated_at=datetime(
            2026, 10, 31, 10, 0, tzinfo=timezone.utc
        ),
    )

    with patch(
        "app.api.projects.create_project",
        return_value=project,
    ) as mock_create:
        response = client.post(
            "/organizations/10/projects/",
            json={
                "name": "AKMORI Development",
                "description": "Backend development",
            },
        )

    assert response.status_code == 201
    assert response.json()["id"] == 1
    assert response.json()["organization_id"] == 10
    assert response.json()["name"] == "AKMORI Development"
    assert response.json()["status"] == "active"

    mock_create.assert_called_once()

    _, kwargs = mock_create.call_args
    assert kwargs["organization_id"] == 10
    assert kwargs["actor_user_id"] == 1
    assert kwargs["project_data"].name == "AKMORI Development"
def test_create_project_rejects_unauthorized_user(authenticated_user):
    with patch(
        "app.api.projects.create_project",
        side_effect=PermissionError("Insufficient organization permissions."),
    ) as mock_create:
        response = client.post(
            "/organizations/10/projects/",
            json={
                "name": "AKMORI Development",
                "description": "Backend development",
            },
        )

    assert response.status_code == 403
    assert response.json()["detail"] == "Insufficient organization permissions."
    mock_create.assert_called_once()
def test_create_project_rejects_invalid_input(authenticated_user):
    with patch("app.api.projects.create_project") as mock_create:
        response = client.post(
            "/organizations/10/projects/",
            json={
                "name": "A",
                "description": "Backend development",
            },
        )

    assert response.status_code == 422
    mock_create.assert_not_called()
def test_create_project_requires_authentication():
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides.pop(get_current_user, None)

    try:
        response = client.post(
            "/organizations/10/projects/",
            json={
                "name": "AKMORI Development",
                "description": "Backend development",
            },
        )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 401
def test_create_project_handles_database_error(authenticated_user):
    with patch(
        "app.api.projects.create_project",
        side_effect=SQLAlchemyError("Database failure"),
    ):
        response = client.post(
            "/organizations/10/projects/",
            json={
                "name": "AKMORI Development",
                "description": "Backend development",
            },
        )

    assert response.status_code == 500
    assert response.json()["detail"] == "Unable to create project."
def test_list_projects(authenticated_user):
    project = SimpleNamespace(
        id=1,
        organization_id=10,
        name="AKMORI Development",
        description="Backend development",
        status="active",
        created_by=1,
        created_at=datetime(2026, 10, 31, 10, 0, tzinfo=timezone.utc),
        updated_at=datetime(2026, 10, 31, 10, 0, tzinfo=timezone.utc),
    )

    with patch(
        "app.api.projects.list_projects",
        return_value=[project],
    ) as mock_list:
        response = client.get("/organizations/10/projects/")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["name"] == "AKMORI Development"
    assert response.json()[0]["organization_id"] == 10

    mock_list.assert_called_once()

    _, kwargs = mock_list.call_args
    assert kwargs["organization_id"] == 10
    assert kwargs["actor_user_id"] == 1
def test_list_projects_rejects_non_member(authenticated_user):
    with patch(
        "app.api.projects.list_projects",
        side_effect=PermissionError("User is not a member of this organization."),
    ) as mock_list:
        response = client.get("/organizations/10/projects/")

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "User is not a member of this organization."
    )
    mock_list.assert_called_once()
def test_list_projects_rejects_invalid_pagination(authenticated_user):
    with patch("app.api.projects.list_projects") as mock_list:
        response = client.get(
            "/organizations/10/projects/?skip=-1&limit=101"
        )

    assert response.status_code == 422
    mock_list.assert_not_called()
def test_list_projects_requires_authentication():
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides.pop(get_current_user, None)

    try:
        response = client.get("/organizations/10/projects/")
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 401
