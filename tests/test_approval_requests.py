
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


def make_approval_request():
    timestamp = datetime(
        2026, 11, 3, 10, 0, tzinfo=timezone.utc
    )

    return SimpleNamespace(
        id=20,
        organization_id=10,
        workflow_id=5,
        workflow_version=2,
        requester_id=7,
        title="Purchase Approval",
        description="Purchase new equipment",
        status="pending",
        current_step=1,
        submitted_at=timestamp,
        completed_at=None,
    )


def test_create_approval_request(authenticated_user):
    approval_request = make_approval_request()

    with patch(
        "app.api.approval_requests.create_approval_request",
        return_value=approval_request,
    ) as mock_create:
        response = client.post(
            "/organizations/10/approval-requests/",
            json={
                "workflow_id": 5,
                "title": "Purchase Approval",
                "description": "Purchase new equipment",
            },
        )

    assert response.status_code == 201
    assert response.json()["id"] == 20
    assert response.json()["organization_id"] == 10
    assert response.json()["workflow_version"] == 2
    assert response.json()["title"] == "Purchase Approval"
    assert response.json()["status"] == "pending"
    assert response.json()["actions"] == []

    mock_create.assert_called_once()
    _, kwargs = mock_create.call_args

    assert kwargs["organization_id"] == 10
    assert kwargs["actor_user_id"] == 7
    assert kwargs["request_data"].workflow_id == 5


def test_create_approval_request_rejects_invalid_input(
    authenticated_user,
):
    with patch(
        "app.api.approval_requests.create_approval_request"
    ) as mock_create:
        response = client.post(
            "/organizations/10/approval-requests/",
            json={
                "workflow_id": 5,
                "title": "A",
            },
        )

    assert response.status_code == 422
    mock_create.assert_not_called()


def test_create_approval_request_rejects_unauthorized_user(
    authenticated_user,
):
    with patch(
        "app.api.approval_requests.create_approval_request",
        side_effect=PermissionError("Not a member."),
    ):
        response = client.post(
            "/organizations/10/approval-requests/",
            json={
                "workflow_id": 5,
                "title": "Purchase Approval",
            },
        )

    assert response.status_code == 403


def test_create_approval_request_rejects_missing_workflow(
    authenticated_user,
):
    with patch(
        "app.api.approval_requests.create_approval_request",
        side_effect=LookupError("Workflow not found."),
    ):
        response = client.post(
            "/organizations/10/approval-requests/",
            json={
                "workflow_id": 999,
                "title": "Purchase Approval",
            },
        )

    assert response.status_code == 404


def test_create_approval_request_handles_database_error(
    authenticated_user,
):
    with patch(
        "app.api.approval_requests.create_approval_request",
        side_effect=SQLAlchemyError("Database failure"),
    ):
        response = client.post(
            "/organizations/10/approval-requests/",
            json={
                "workflow_id": 5,
                "title": "Purchase Approval",
            },
        )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Unable to create approval request."
    )


def test_list_approval_requests(authenticated_user):
    approval_request = make_approval_request()

    with patch(
        "app.api.approval_requests.list_approval_requests",
        return_value=[approval_request],
    ) as mock_list:
        response = client.get(
            "/organizations/10/approval-requests/"
        )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == 20
    assert response.json()[0]["title"] == "Purchase Approval"

    mock_list.assert_called_once()
    _, kwargs = mock_list.call_args

    assert kwargs["organization_id"] == 10
    assert kwargs["actor_user_id"] == 7


def test_list_approval_requests_rejects_invalid_pagination(
    authenticated_user,
):
    with patch(
        "app.api.approval_requests.list_approval_requests"
    ) as mock_list:
        response = client.get(
            "/organizations/10/approval-requests/?skip=-1&limit=101"
        )

    assert response.status_code == 422
    mock_list.assert_not_called()


def test_list_approval_requests_rejects_non_member(
    authenticated_user,
):
    with patch(
        "app.api.approval_requests.list_approval_requests",
        side_effect=PermissionError("Not a member."),
    ):
        response = client.get(
            "/organizations/10/approval-requests/"
        )

    assert response.status_code == 403


def test_approve_request(authenticated_user):
    approval_request = make_approval_request()
    approval_request.current_step = 2

    with patch(
        "app.api.approval_requests.decide_approval_request",
        return_value=approval_request,
    ) as mock_decide:
        response = client.post(
            "/organizations/10/approval-requests/20/decisions",
            json={
                "decision": "approve",
                "comments": "Approved.",
                "signature_attestation": True,
            },
        )

    assert response.status_code == 200
    assert response.json()["id"] == 20
    assert response.json()["current_step"] == 2
    assert response.json()["status"] == "pending"

    mock_decide.assert_called_once()
    _, kwargs = mock_decide.call_args

    assert kwargs["organization_id"] == 10
    assert kwargs["request_id"] == 20
    assert kwargs["actor_user_id"] == 7
    assert kwargs["decision_data"].decision == "approve"
    assert kwargs["decision_data"].signature_attestation is True


def test_reject_request(authenticated_user):
    approval_request = make_approval_request()
    approval_request.status = "rejected"
    approval_request.completed_at = datetime.now(timezone.utc)

    with patch(
        "app.api.approval_requests.decide_approval_request",
        return_value=approval_request,
    ) as mock_decide:
        response = client.post(
            "/organizations/10/approval-requests/20/decisions",
            json={
                "decision": "reject",
                "comments": "Request rejected.",
                "signature_attestation": True,
            },
        )

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"

    mock_decide.assert_called_once()
    decision_data = mock_decide.call_args.kwargs["decision_data"]

    assert decision_data.decision == "reject"
    assert decision_data.signature_attestation is True


def test_decision_rejects_missing_attestation(authenticated_user):
    with patch(
        "app.api.approval_requests.decide_approval_request"
    ) as mock_decide:
        response = client.post(
            "/organizations/10/approval-requests/20/decisions",
            json={
                "decision": "approve",
                "comments": "Approved.",
            },
        )

    assert response.status_code == 422
    mock_decide.assert_not_called()


def test_decision_rejects_unauthorized_approver(
    authenticated_user,
):
    with patch(
        "app.api.approval_requests.decide_approval_request",
        side_effect=PermissionError(
            "You are not authorized to decide this approval step."
        ),
    ):
        response = client.post(
            "/organizations/10/approval-requests/20/decisions",
            json={
                "decision": "approve",
                "signature_attestation": True,
            },
        )

    assert response.status_code == 403


def test_decision_rejects_missing_request(authenticated_user):
    with patch(
        "app.api.approval_requests.decide_approval_request",
        side_effect=LookupError("Approval request not found."),
    ):
        response = client.post(
            "/organizations/10/approval-requests/999/decisions",
            json={
                "decision": "approve",
                "signature_attestation": True,
            },
        )

    assert response.status_code == 404


def test_decision_handles_database_error(authenticated_user):
    with patch(
        "app.api.approval_requests.decide_approval_request",
        side_effect=SQLAlchemyError("Database failure"),
    ):
        response = client.post(
            "/organizations/10/approval-requests/20/decisions",
            json={
                "decision": "approve",
                "signature_attestation": True,
            },
        )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Unable to process approval decision."
    )
