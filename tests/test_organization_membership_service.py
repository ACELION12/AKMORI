
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.organization_membership import OrganizationMembership
from app.schemas.organization_membership import (
    OrganizationMemberCreate,
    OrganizationMemberRoleUpdate,
    OrganizationOwnershipTransfer,
)
from app.services.organization_membership_service import (
    add_organization_member,
    get_organization_membership,
    list_organization_members,
    require_organization_membership,
    require_organization_roles,
    transfer_organization_ownership,
    update_organization_member_role,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

def test_get_organization_membership():
    db = MagicMock()
    membership = OrganizationMembership(
        organization_id=1,
        user_id=7,
        role="member",
    )
    db.scalar.return_value = membership

    result = get_organization_membership(db, 1, 7)

    assert result is membership
    db.scalar.assert_called_once()


def test_require_membership_rejects_non_member():
    db = MagicMock()
    db.scalar.return_value = None

    with pytest.raises(PermissionError):
        require_organization_membership(db, 1, 7)


def test_require_roles_rejects_member():
    db = MagicMock()
    db.scalar.return_value = OrganizationMembership(
        organization_id=1,
        user_id=7,
        role="member",
    )

    with pytest.raises(PermissionError):
        require_organization_roles(db, 1, 7, {"owner", "admin"})


def test_require_roles_accepts_admin():
    db = MagicMock()
    db.scalar.return_value = OrganizationMembership(
        organization_id=1,
        user_id=7,
        role="admin",
    )

    result = require_organization_roles(
        db, 1, 7, {"owner", "admin"}
    )

    assert result.role == "admin"


def test_list_organization_members_filters_by_organization():
    db = MagicMock()
    db.execute.return_value.all.return_value = []

    result = list_organization_members(db, organization_id=5)

    assert result == []

    statement = db.execute.call_args.args[0]
    sql = str(statement.compile(compile_kwargs={"literal_binds": True}))

    assert "organization_memberships.organization_id = 5" in sql
    assert "JOIN users" in sql


def test_add_member_rejects_non_admin():
    db = MagicMock()

    with patch(
        "app.services.organization_membership_service.require_organization_roles",
        side_effect=PermissionError("Insufficient permissions."),
    ):
        with pytest.raises(PermissionError):
            add_organization_member(
                db=db,
                organization_id=1,
                actor_user_id=7,
                member_data=OrganizationMemberCreate(
                    email="newmember@example.com"
                ),
            )

    db.commit.assert_not_called()


def test_add_member_rejects_unknown_email():
    db = MagicMock()
    db.scalar.return_value = None

    with patch(
        "app.services.organization_membership_service.require_organization_roles"
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=None,
    ):
        with pytest.raises(ValueError, match="No user found"):
            add_organization_member(
                db=db,
                organization_id=1,
                actor_user_id=7,
                member_data=OrganizationMemberCreate(
                    email="missing@example.com"
                ),
            )

    db.commit.assert_not_called()


def test_add_member_rejects_duplicate_membership():
    db = MagicMock()
    user = MagicMock(id=8, is_active=True)
    existing_membership = MagicMock()
    db.scalar.return_value = user

    with patch(
        "app.services.organization_membership_service.require_organization_roles"
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=existing_membership,
    ):
        with pytest.raises(ValueError, match="already a member"):
            add_organization_member(
                db=db,
                organization_id=1,
                actor_user_id=7,
                member_data=OrganizationMemberCreate(
                    email="existing@example.com"
                ),
            )

    db.commit.assert_not_called()


def test_add_member_assigns_member_role():
    db = MagicMock()
    user = MagicMock(id=8, is_active=True)
    db.scalar.return_value = user

    def refresh_membership(membership):
        membership.id = 20

    db.refresh.side_effect = refresh_membership

    with patch(
        "app.services.organization_membership_service.require_organization_roles"
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=None,
    ):
        membership, returned_user = add_organization_member(
            db=db,
            organization_id=1,
            actor_user_id=7,
            member_data=OrganizationMemberCreate(
                email="newmember@example.com"
            ),
        )

    assert returned_user is user
    assert membership.organization_id == 1
    assert membership.user_id == 8
    assert membership.role == "member"
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(membership)


def test_add_member_rolls_back_on_integrity_error():
    db = MagicMock()
    user = MagicMock(id=8, is_active=True)
    db.scalar.return_value = user
    db.commit.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("constraint violation"),
    )

    with patch(
        "app.services.organization_membership_service.require_organization_roles"
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=None,
    ):
        with pytest.raises(ValueError, match="already a member"):
            add_organization_member(
                db=db,
                organization_id=1,
                actor_user_id=7,
                member_data=OrganizationMemberCreate(
                    email="newmember@example.com"
                ),
            )

    db.rollback.assert_called_once()
    db.refresh.assert_not_called()


def test_update_member_role_requires_owner():
    db = MagicMock()

    with patch(
        "app.services.organization_membership_service.require_organization_roles",
        side_effect=PermissionError("Insufficient permissions."),
    ):
        with pytest.raises(PermissionError):
            update_organization_member_role(
                db=db,
                organization_id=1,
                actor_user_id=7,
                target_user_id=8,
                role_data=OrganizationMemberRoleUpdate(role="admin"),
            )

    db.commit.assert_not_called()


def test_owner_can_promote_member_to_admin():
    db = MagicMock()
    membership = OrganizationMembership(
        organization_id=1,
        user_id=8,
        role="member",
    )
    user = MagicMock(id=8)

    with patch(
        "app.services.organization_membership_service.require_organization_roles"
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=membership,
    ):
        db.get.return_value = user

        result_membership, result_user = update_organization_member_role(
            db=db,
            organization_id=1,
            actor_user_id=7,
            target_user_id=8,
            role_data=OrganizationMemberRoleUpdate(role="admin"),
        )

    assert result_membership.role == "admin"
    assert result_user is user
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(membership)


def test_owner_can_demote_admin_to_member():
    db = MagicMock()
    membership = OrganizationMembership(
        organization_id=1,
        user_id=8,
        role="admin",
    )
    user = MagicMock(id=8)

    with patch(
        "app.services.organization_membership_service.require_organization_roles"
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=membership,
    ):
        db.get.return_value = user

        result_membership, result_user = update_organization_member_role(
            db=db,
            organization_id=1,
            actor_user_id=7,
            target_user_id=8,
            role_data=OrganizationMemberRoleUpdate(role="member"),
        )

    assert result_membership.role == "member"
    assert result_user is user
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(membership)

def test_owner_cannot_change_own_role():
    db = MagicMock()

    with patch(
        "app.services.organization_membership_service.require_organization_roles"
    ):
        with pytest.raises(
            ValueError, match="cannot change your own role"
        ):
            update_organization_member_role(
                db=db,
                organization_id=1,
                actor_user_id=7,
                target_user_id=7,
                role_data=OrganizationMemberRoleUpdate(role="member"),
            )

    db.commit.assert_not_called()


def test_owner_cannot_change_another_owners_role():
    db = MagicMock()

    owner_membership = OrganizationMembership(
        organization_id=1,
        user_id=8,
        role="owner",
    )

    with patch(
        "app.services.organization_membership_service.require_organization_roles"
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=owner_membership,
    ):
        with pytest.raises(
            ValueError, match="ownership transfer operation"
        ):
            update_organization_member_role(
                db=db,
                organization_id=1,
                actor_user_id=7,
                target_user_id=8,
                role_data=OrganizationMemberRoleUpdate(role="member"),
            )

    db.commit.assert_not_called()


def test_update_role_rejects_nonexistent_membership():
    db = MagicMock()

    with patch(
        "app.services.organization_membership_service.require_organization_roles"
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=None,
    ):
        with pytest.raises(
            ValueError, match="not a member"
        ):
            update_organization_member_role(
                db=db,
                organization_id=1,
                actor_user_id=7,
                target_user_id=8,
                role_data=OrganizationMemberRoleUpdate(role="admin"),
            )

    db.commit.assert_not_called()


def test_owner_can_transfer_organization_ownership():
    db = MagicMock()

    current_owner = OrganizationMembership(
        organization_id=1,
        user_id=7,
        role="owner",
    )
    new_owner_membership = OrganizationMembership(
        organization_id=1,
        user_id=8,
        role="member",
    )
    new_owner = MagicMock(id=8, is_active=True)

    with patch(
        "app.services.organization_membership_service.require_organization_roles",
        return_value=current_owner,
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=new_owner_membership,
    ):
        db.get.return_value = new_owner

        result_membership, result_user = transfer_organization_ownership(
            db=db,
            organization_id=1,
            actor_user_id=7,
            transfer_data=OrganizationOwnershipTransfer(
                new_owner_user_id=8
            ),
        )

    assert current_owner.role == "admin"
    assert new_owner_membership.role == "owner"
    assert result_membership is new_owner_membership
    assert result_user is new_owner
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(new_owner_membership)


def test_non_owner_cannot_transfer_organization_ownership():
    db = MagicMock()

    with patch(
        "app.services.organization_membership_service.require_organization_roles",
        side_effect=PermissionError("Insufficient permissions."),
    ):
        with pytest.raises(PermissionError, match="Insufficient permissions"):
            transfer_organization_ownership(
                db=db,
                organization_id=1,
                actor_user_id=7,
                transfer_data=OrganizationOwnershipTransfer(
                    new_owner_user_id=8
                ),
            )

    db.commit.assert_not_called()


def test_transfer_rejects_non_member_target():
    db = MagicMock()

    with patch(
        "app.services.organization_membership_service.require_organization_roles"
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=None,
    ):
        with pytest.raises(
            ValueError,
            match="must already be a member",
        ):
            transfer_organization_ownership(
                db=db,
                organization_id=1,
                actor_user_id=7,
                transfer_data=OrganizationOwnershipTransfer(
                    new_owner_user_id=8
                ),
            )

    db.commit.assert_not_called()


def test_transfer_rolls_back_on_database_error():
    db = MagicMock()

    current_owner = OrganizationMembership(
        organization_id=1,
        user_id=7,
        role="owner",
    )
    new_owner_membership = OrganizationMembership(
        organization_id=1,
        user_id=8,
        role="member",
    )
    new_owner = MagicMock(id=8, is_active=True)

    db.get.return_value = new_owner
    db.commit.side_effect = SQLAlchemyError("Database failure")

    with patch(
        "app.services.organization_membership_service.require_organization_roles",
        return_value=current_owner,
    ), patch(
        "app.services.organization_membership_service.get_organization_membership",
        return_value=new_owner_membership,
    ):
        with pytest.raises(SQLAlchemyError, match="Database failure"):
            transfer_organization_ownership(
                db=db,
                organization_id=1,
                actor_user_id=7,
                transfer_data=OrganizationOwnershipTransfer(
                    new_owner_user_id=8
                ),
            )

    db.rollback.assert_called_once()
    db.refresh.assert_not_called()
    db.rollback.assert_called_once()
