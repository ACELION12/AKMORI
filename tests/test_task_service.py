
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.models.task import Task
from app.schemas.task import TaskCreate, TaskUpdate
from app.services.task_service import (
    _validate_assignee,
    archive_task,
    create_task,
    list_tasks,
    update_task,
)


def test_create_task_success():
    db = MagicMock()
    task = MagicMock(spec=Task)

    with (
        patch("app.services.task_service.Task", return_value=task),
        patch("app.services.task_service.require_organization_membership"),
        patch("app.services.task_service._get_project"),
        patch("app.services.task_service._validate_assignee"),
    ):
        result = create_task(
            db=db,
            organization_id=10,
            project_id=5,
            actor_user_id=7,
            task_data=TaskCreate(title="Prepare API"),
        )

    assert result is task
    db.add.assert_called_once_with(task)
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(task)


def test_create_task_rejects_non_member():
    db = MagicMock()

    with patch(
        "app.services.task_service.require_organization_membership",
        side_effect=PermissionError("Not a member."),
    ):
        with pytest.raises(PermissionError):
            create_task(
                db=db,
                organization_id=10,
                project_id=5,
                actor_user_id=8,
                task_data=TaskCreate(title="Prepare API"),
            )

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_list_tasks_excludes_archived_tasks():
    db = MagicMock()
    expected_tasks = [MagicMock(spec=Task)]
    db.scalars.return_value.all.return_value = expected_tasks

    with (
        patch("app.services.task_service.require_organization_membership"),
        patch("app.services.task_service._get_project"),
    ):
        result = list_tasks(
            db=db,
            organization_id=10,
            project_id=5,
            actor_user_id=7,
        )

    assert result == expected_tasks

    statement = db.scalars.call_args.args[0]
    compiled = str(
        statement.compile(compile_kwargs={"literal_binds": True})
    )
    assert "tasks.archived_at IS NULL" in compiled
    assert "tasks.project_id = 5" in compiled


def test_validate_assignee_rejects_non_member():
    db = MagicMock()
    db.get.return_value = SimpleNamespace(is_active=True)

    with patch(
        "app.services.task_service.get_organization_membership",
        return_value=None,
    ):
        with pytest.raises(ValueError, match="not a member"):
            _validate_assignee(
                db=db,
                organization_id=10,
                assigned_to=99,
            )



def test_update_task_success_for_creator():
    db = MagicMock()
    task = SimpleNamespace(
        created_by=7,
        assigned_to=None,
        title="Old title",
        archived_at=None,
    )

    with (
        patch(
            "app.services.task_service.require_organization_membership",
            return_value=SimpleNamespace(role="member"),
        ),
        patch(
            "app.services.task_service._get_task",
            return_value=task,
        ),
    ):
        result = update_task(
            db=db,
            organization_id=10,
            project_id=5,
            task_id=20,
            actor_user_id=7,
            task_data=TaskUpdate(title="Updated title"),
        )

    assert result.title == "Updated title"
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(task)


def test_update_task_rejects_unrelated_member():
    db = MagicMock()
    task = SimpleNamespace(
        created_by=7,
        assigned_to=9,
        title="Original",
        archived_at=None,
    )

    with (
        patch(
            "app.services.task_service.require_organization_membership",
            return_value=SimpleNamespace(role="member"),
        ),
        patch(
            "app.services.task_service._get_task",
            return_value=task,
        ),
    ):
        with pytest.raises(PermissionError):
            update_task(
                db=db,
                organization_id=10,
                project_id=5,
                task_id=20,
                actor_user_id=8,
                task_data=TaskUpdate(title="Unauthorized change"),
            )

    db.commit.assert_not_called()

def test_archive_task_success_for_admin():
    db = MagicMock()
    task = SimpleNamespace(archived_at=None)

    with (
        patch("app.services.task_service.require_organization_roles"),
        patch(
            "app.services.task_service._get_task",
            return_value=task,
        ),
    ):
        result = archive_task(
            db=db,
            organization_id=10,
            project_id=5,
            task_id=20,
            actor_user_id=7,
        )

    assert result.archived_at is not None
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(task)


def test_archive_task_rejects_non_admin():
    db = MagicMock()

    with patch(
        "app.services.task_service.require_organization_roles",
        side_effect=PermissionError("Permission denied."),
    ):
        with pytest.raises(PermissionError):
            archive_task(
                db=db,
                organization_id=10,
                project_id=5,
                task_id=20,
                actor_user_id=8,
            )

    db.commit.assert_not_called()
