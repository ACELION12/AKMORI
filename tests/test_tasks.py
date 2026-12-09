
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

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
        id=7,
        is_active=True,
    )

    yield

    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous_overrides)


def make_task():
    timestamp = datetime(2026, 11, 2, 10, 0, tzinfo=timezone.utc)

    return SimpleNamespace(
        id=20,
        project_id=5,
        title="Prepare API",
        description="Build task endpoints",
        assigned_to=7,
        created_by=7,
        status="todo",
        priority="medium",
        due_at=None,
        created_at=timestamp,
        updated_at=timestamp,
    )


def test_create_task(authenticated_user):
    task = make_task()

    with patch(
        "app.api.tasks.create_task",
        return_value=task,
    ) as mock_create:
        response = client.post(
            "/organizations/10/projects/5/tasks/",
            json={
                "title": "Prepare API",
                "description": "Build task endpoints",
                "assigned_to": 7,
            },
        )

    assert response.status_code == 201
    assert response.json()["id"] == 20
    assert response.json()["project_id"] == 5
    assert response.json()["title"] == "Prepare API"

    mock_create.assert_called_once()
    _, kwargs = mock_create.call_args
    assert kwargs["organization_id"] == 10
    assert kwargs["project_id"] == 5
    assert kwargs["actor_user_id"] == 7


def test_create_task_rejects_invalid_input(authenticated_user):
    with patch("app.api.tasks.create_task") as mock_create:
        response = client.post(
            "/organizations/10/projects/5/tasks/",
            json={"title": "A"},
        )

    assert response.status_code == 422
    mock_create.assert_not_called()


def test_create_task_rejects_unauthorized_user(authenticated_user):
    with patch(
        "app.api.tasks.create_task",
        side_effect=PermissionError("Not a member."),
    ):
        response = client.post(
            "/organizations/10/projects/5/tasks/",
            json={"title": "Prepare API"},
        )

    assert response.status_code == 403


def test_create_task_handles_database_error(authenticated_user):
    with patch(
        "app.api.tasks.create_task",
        side_effect=SQLAlchemyError("Database failure"),
    ):
        response = client.post(
            "/organizations/10/projects/5/tasks/",
            json={"title": "Prepare API"},
        )

    assert response.status_code == 500
    assert response.json()["detail"] == "Unable to create task."


def test_list_tasks(authenticated_user):
    task = make_task()

    with patch(
        "app.api.tasks.list_tasks",
        return_value=[task],
    ) as mock_list:
        response = client.get(
            "/organizations/10/projects/5/tasks/"
        )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["title"] == "Prepare API"

    mock_list.assert_called_once()
    _, kwargs = mock_list.call_args
    assert kwargs["organization_id"] == 10
    assert kwargs["project_id"] == 5
    assert kwargs["actor_user_id"] == 7


def test_list_tasks_rejects_invalid_pagination(authenticated_user):
    with patch("app.api.tasks.list_tasks") as mock_list:
        response = client.get(
            "/organizations/10/projects/5/tasks/?skip=-1&limit=101"
        )

    assert response.status_code == 422
    mock_list.assert_not_called()


def test_update_task(authenticated_user):
    task = make_task()
    task.title = "Updated task"

    with patch(
        "app.api.tasks.update_task",
        return_value=task,
    ) as mock_update:
        response = client.patch(
            "/organizations/10/projects/5/tasks/20",
            json={"title": "Updated task"},
        )

    assert response.status_code == 200
    assert response.json()["title"] == "Updated task"
    mock_update.assert_called_once()


def test_update_task_rejects_unauthorized_user(authenticated_user):
    with patch(
        "app.api.tasks.update_task",
        side_effect=PermissionError("You cannot update this task."),
    ):
        response = client.patch(
            "/organizations/10/projects/5/tasks/20",
            json={"title": "Unauthorized update"},
        )

    assert response.status_code == 403


def test_archive_task(authenticated_user):
    task = make_task()

    with patch(
        "app.api.tasks.archive_task",
        return_value=task,
    ) as mock_archive:
        response = client.post(
            "/organizations/10/projects/5/tasks/20/archive"
        )

    assert response.status_code == 200
    mock_archive.assert_called_once()

    _, kwargs = mock_archive.call_args
    assert kwargs["organization_id"] == 10
    assert kwargs["project_id"] == 5
    assert kwargs["task_id"] == 20
    assert kwargs["actor_user_id"] == 7


def test_archive_task_rejects_unauthorized_user(authenticated_user):
    with patch(
        "app.api.tasks.archive_task",
        side_effect=PermissionError("Permission denied."),
    ):
        response = client.post(
            "/organizations/10/projects/5/tasks/20/archive"
        )

    assert response.status_code == 403
def test_update_task_rejects_null_title(authenticated_user):

    with patch("app.api.tasks.update_task") as mock_update:

        response = client.patch(
            "/organizations/10/projects/5/tasks/20",
            json={"title": None},
        )

    assert response.status_code == 422
    mock_update.assert_not_called()