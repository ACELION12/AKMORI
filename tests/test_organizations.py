
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone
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



def test_create_organization(authenticated_user):
    organization = SimpleNamespace(
        id=1,
        name="AKMORI Labs",
        slug="akmori-labs",
        is_active=True,
        created_at=datetime(
            2026, 10, 26, 10, 0, tzinfo=timezone.utc
        ),
    )

    with patch(
        "app.api.organizations.create_organization",
        return_value=organization,
    ) as mock_create:
        response = client.post(
            "/organizations/",
            json={
                "name": "AKMORI Labs",
                "slug": "akmori-labs",
            },
        )

    assert response.status_code == 201
    assert response.json()["name"] == "AKMORI Labs"
    assert response.json()["slug"] == "akmori-labs"

    _, kwargs = mock_create.call_args
    assert kwargs["owner_id"] == 1



@pytest.mark.parametrize(
    "payload",
    [
        {"name": "A", "slug": "akmori"},
        {"name": "AKMORI Labs", "slug": "AKMORI"},
        {"name": "AKMORI Labs", "slug": "akmori labs"},
        {"name": "AKMORI Labs", "slug": "-akmori"},
    ],
)
def test_create_organization_rejects_invalid_input(
    authenticated_user,
    payload,
):
    with patch(
        "app.api.organizations.create_organization"
    ) as mock_create:
        response = client.post("/organizations/", json=payload)

    assert response.status_code == 422
    mock_create.assert_not_called()


def test_create_organization_rejects_duplicate_slug(
    authenticated_user,
):
    with patch(
        "app.api.organizations.create_organization",
        side_effect=ValueError(
            "An organization with this slug already exists."
        ),
    ):
        response = client.post(
            "/organizations/",
            json={
                "name": "AKMORI Labs",
                "slug": "akmori-labs",
            },
        )

    assert response.status_code == 409


def test_list_organizations(authenticated_user):
    organization = SimpleNamespace(
        id=1,
        name="AKMORI Labs",
        slug="akmori-labs",
        is_active=True,
        created_at=datetime(
            2026, 10, 26, 10, 0, tzinfo=timezone.utc
        ),
    )

    with patch(
        "app.api.organizations.list_organizations",
        return_value=[organization],
    ):
        response = client.get("/organizations/")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["name"] == "AKMORI Labs"
    assert response.json()[0]["slug"] == "akmori-labs"



def test_list_organizations_passes_pagination(
    authenticated_user,
):
    with patch(
        "app.api.organizations.list_organizations",
        return_value=[],
    ) as mock_list:
        response = client.get(
            "/organizations/?skip=20&limit=10"
        )

    assert response.status_code == 200
    mock_list.assert_called_once()

    _, kwargs = mock_list.call_args
    assert kwargs["user_id"] == 1
    assert kwargs["skip"] == 20
    assert kwargs["limit"] == 10


def test_list_organizations_passes_authenticated_user_id(
    authenticated_user,
):
    with patch(
        "app.api.organizations.list_organizations",
        return_value=[],
    ) as mock_list:
        response = client.get("/organizations/")

    assert response.status_code == 200

    _, kwargs = mock_list.call_args
    assert kwargs["user_id"] == 1


@pytest.mark.parametrize(
    "query",
    ["?skip=-1", "?limit=0", "?limit=101"],
)
def test_list_organizations_rejects_invalid_pagination(
    authenticated_user,
    query,
):
    with patch(
        "app.api.organizations.list_organizations"
    ) as mock_list:
        response = client.get(f"/organizations/{query}")

    assert response.status_code == 422
    mock_list.assert_not_called()


def test_organizations_reject_missing_token():
    response = client.get("/organizations/")

    assert response.status_code == 401


def test_list_organizations_handles_database_error(
    authenticated_user,
):
    with patch(
        "app.api.organizations.list_organizations",
        side_effect=SQLAlchemyError("private database details"),
    ):
        response = client.get("/organizations/")

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Unable to retrieve organizations."
    )
    assert "private database details" not in response.text


def test_list_organization_members(authenticated_user):
    membership = SimpleNamespace(
        user_id=1,
        role="owner",
        created_at=datetime(2026, 10, 26, 10, 0, tzinfo=timezone.utc),
    )
    user = SimpleNamespace(
        full_name="Test Owner",
        email="owner@example.com",
    )

    with (
        patch(
            "app.api.organizations.require_organization_membership",
            return_value=membership,
        ) as mock_authorize,
        patch(
            "app.api.organizations.list_organization_members",
            return_value=[(membership, user)],
        ) as mock_list,
    ):
        response = client.get("/organizations/1/members")

    assert response.status_code == 200
    assert response.json() == [
        {
            "user_id": 1,
            "full_name": "Test Owner",
            "email": "owner@example.com",
            "role": "owner",
            "created_at": "2026-10-26T10:00:00Z",
        }
    ]

    mock_authorize.assert_called_once()
    mock_list.assert_called_once_with(
        db=mock_authorize.call_args.kwargs.get("db"),
        organization_id=1,
    )


def test_list_organization_members_rejects_non_member(
    authenticated_user,
):
    with patch(
        "app.api.organizations.require_organization_membership",
        side_effect=PermissionError(
            "You are not a member of this organization."
        ),
    ):
        response = client.get("/organizations/99/members")

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "You are not a member of this organization."
    )


def test_list_organization_members_rejects_missing_token():
    response = client.get("/organizations/1/members")

    assert response.status_code == 401


def test_list_organization_members_handles_database_error(
    authenticated_user,
):
    with patch(
        "app.api.organizations.require_organization_membership",
        side_effect=SQLAlchemyError("private database details"),
    ):
        response = client.get("/organizations/1/members")

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Unable to retrieve organization members."
    )
    assert "private database details" not in response.text


def test_add_organization_member(authenticated_user):
    membership = SimpleNamespace(
        user_id=2,
        role="member",
        created_at=datetime(2026, 10, 26, 10, 0, tzinfo=timezone.utc),
    )
    user = SimpleNamespace(
        id=2,
        full_name="New Member",
        email="newmember@example.com",
    )

    with patch(
        "app.api.organizations.add_organization_member",
        return_value=(membership, user),
    ) as mock_add:
        response = client.post(
            "/organizations/1/members",
            json={"email": "newmember@example.com"},
        )

    assert response.status_code == 201
    assert response.json()["user_id"] == 2
    assert response.json()["role"] == "member"

    mock_add.assert_called_once()
    assert mock_add.call_args.kwargs["organization_id"] == 1
    assert mock_add.call_args.kwargs["actor_user_id"] == 1


def test_add_organization_member_rejects_non_admin(
    authenticated_user,
):
    with patch(
        "app.api.organizations.add_organization_member",
        side_effect=PermissionError("Insufficient permissions."),
    ):
        response = client.post(
            "/organizations/1/members",
            json={"email": "newmember@example.com"},
        )

    assert response.status_code == 403


def test_add_organization_member_rejects_unknown_email(
    authenticated_user,
):
    with patch(
        "app.api.organizations.add_organization_member",
        side_effect=ValueError(
            "No user found with this email address."
        ),
    ):
        response = client.post(
            "/organizations/1/members",
            json={"email": "missing@example.com"},
        )

    assert response.status_code == 404


def test_add_organization_member_rejects_duplicate(
    authenticated_user,
):
    with patch(
        "app.api.organizations.add_organization_member",
        side_effect=ValueError(
            "This user is already a member of the organization."
        ),
    ):
        response = client.post(
            "/organizations/1/members",
            json={"email": "existing@example.com"},
        )

    assert response.status_code == 409


def test_add_organization_member_rejects_missing_token():
    response = client.post(
        "/organizations/1/members",
        json={"email": "newmember@example.com"},
    )

    assert response.status_code == 401


def test_update_organization_member_role(authenticated_user):
    membership = SimpleNamespace(
        user_id=2,
        role="admin",
        created_at=datetime(
            2026, 10, 26, 10, 0, tzinfo=timezone.utc
        ),
    )
    user = SimpleNamespace(
        full_name="Test Member",
        email="member@example.com",
    )

    with patch(
        "app.api.organizations.update_organization_member_role",
        return_value=(membership, user),
    ) as mock_update:
        response = client.patch(
            "/organizations/1/members/2/role",
            json={"role": "admin"},
        )

    assert response.status_code == 200
    assert response.json()["user_id"] == 2
    assert response.json()["role"] == "admin"

    mock_update.assert_called_once()
    assert mock_update.call_args.kwargs["organization_id"] == 1
    assert mock_update.call_args.kwargs["actor_user_id"] == 1
    assert mock_update.call_args.kwargs["target_user_id"] == 2


def test_update_organization_member_role_rejects_non_owner(
    authenticated_user,
):
    with patch(
        "app.api.organizations.update_organization_member_role",
        side_effect=PermissionError("Insufficient permissions."),
    ) as mock_update:
        response = client.patch(
            "/organizations/1/members/2/role",
            json={"role": "admin"},
        )

    assert response.status_code == 403
    mock_update.assert_called_once()


def test_update_organization_member_role_rejects_missing_member(
    authenticated_user,
):
    with patch(
        "app.api.organizations.update_organization_member_role",
        side_effect=ValueError(
            "This user is not a member of the organization."
        ),
    ):
        response = client.patch(
            "/organizations/1/members/99/role",
            json={"role": "admin"},
        )

    assert response.status_code == 404


def test_update_organization_member_role_rejects_owner_assignment(
    authenticated_user,
):
    with patch(
        "app.api.organizations.update_organization_member_role"
    ) as mock_update:
        response = client.patch(
            "/organizations/1/members/2/role",
            json={"role": "owner"},
        )

    assert response.status_code == 422
    mock_update.assert_not_called()


def test_transfer_organization_ownership(authenticated_user):
    membership = SimpleNamespace(
        user_id=2,
        role="owner",
        created_at=datetime(
            2026, 10, 26, 10, 0, tzinfo=timezone.utc
        ),
    )
    user = SimpleNamespace(
        full_name="New Owner",
        email="newowner@example.com",
    )

    with patch(
        "app.api.organizations.transfer_organization_ownership",
        return_value=(membership, user),
    ) as mock_transfer:
        response = client.post(
            "/organizations/1/transfer-ownership",
            json={"new_owner_user_id": 2},
        )

    assert response.status_code == 200
    assert response.json()["user_id"] == 2
    assert response.json()["full_name"] == "New Owner"
    assert response.json()["role"] == "owner"

    mock_transfer.assert_called_once()
    assert mock_transfer.call_args.kwargs["organization_id"] == 1
    assert mock_transfer.call_args.kwargs["actor_user_id"] == 1
    assert (
        mock_transfer.call_args.kwargs["transfer_data"].new_owner_user_id
        == 2
    )
