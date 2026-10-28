
from sqlalchemy import select
from app.models.organization import Organization
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.organization_membership import OrganizationMembership
from app.models.user import User
from app.schemas.organization_membership import (
    OrganizationMemberCreate,
    OrganizationMemberRoleUpdate,
    OrganizationOwnershipTransfer,
)


def get_organization_membership(
    db: Session,
    organization_id: int,
    user_id: int,
) -> OrganizationMembership | None:
    statement = select(OrganizationMembership).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == user_id,
    )
    return db.scalar(statement)


def require_organization_membership(
    db: Session,
    organization_id: int,
    user_id: int,
) -> OrganizationMembership:
    membership = get_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=user_id,
    )

    if membership is None:
        raise PermissionError(
            "You are not a member of this organization."
        )

    return membership


def require_organization_roles(
    db: Session,
    organization_id: int,
    user_id: int,
    allowed_roles: set[str],
) -> OrganizationMembership:
    membership = require_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=user_id,
    )

    if membership.role not in allowed_roles:
        raise PermissionError(
            "You do not have permission to perform this action."
        )

    return membership


def list_organization_members(
    db: Session,
    organization_id: int,
) -> list[tuple[OrganizationMembership, User]]:
    statement = (
        select(OrganizationMembership, User)
        .join(
            User,
            OrganizationMembership.user_id == User.id,
        )
        .where(
            OrganizationMembership.organization_id == organization_id
        )
        .order_by(OrganizationMembership.id)
    )
    return list(db.execute(statement).all())


def add_organization_member(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    member_data: OrganizationMemberCreate,
) -> tuple[OrganizationMembership, User]:
    require_organization_roles(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
        allowed_roles={"owner", "admin"},
    )

    statement = select(User).where(
        User.email == member_data.email.strip().lower()
    )
    user = db.scalar(statement)

    if user is None:
        raise ValueError("No user found with this email address.")

    if not user.is_active:
        raise ValueError("This user account is inactive.")

    existing_membership = get_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=user.id,
    )

    if existing_membership is not None:
        raise ValueError(
            "This user is already a member of the organization."
        )

    membership = OrganizationMembership(
        organization_id=organization_id,
        user_id=user.id,
        role="member",
    )

    try:
        db.add(membership)
        db.commit()
        db.refresh(membership)
    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "This user is already a member of the organization."
        ) from exc
    except SQLAlchemyError:
        db.rollback()
        raise

    return membership, user


def update_organization_member_role(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    target_user_id: int,
    role_data: OrganizationMemberRoleUpdate,
) -> tuple[OrganizationMembership, User]:
    # Only the current owner can change member roles.
    require_organization_roles(
        db=db,
        organization_id=organization_id,
        user_id=actor_user_id,
        allowed_roles={"owner"},
    )

    if actor_user_id == target_user_id:
        raise ValueError("You cannot change your own role.")

    membership = get_organization_membership(
        db=db,
        organization_id=organization_id,
        user_id=target_user_id,
    )

    if membership is None:
        raise ValueError(
            "This user is not a member of the organization."
        )

    # Ownership changes must use the dedicated transfer operation.
    if membership.role == "owner":
        raise ValueError(
            "An owner's role cannot be changed here. "
            "Use the ownership transfer operation."
        )

    if membership.role not in {"admin", "member"}:
        raise ValueError("The target member has an invalid role.")

    user = db.get(User, target_user_id)

    if user is None:
        raise ValueError("User account not found.")

    membership.role = role_data.role

    try:
        db.commit()
        db.refresh(membership)
    except SQLAlchemyError:
        db.rollback()
        raise

    return membership, user



def transfer_organization_ownership(
    db: Session,
    organization_id: int,
    actor_user_id: int,
    transfer_data: OrganizationOwnershipTransfer,
) -> tuple[OrganizationMembership, User]:
    try:
        # Lock the organization row to coordinate concurrent transfers.
        organization = db.execute(
            select(Organization)
            .where(Organization.id == organization_id)
            .with_for_update()
        ).scalar_one_or_none()

        if organization is None:
            raise ValueError("Organization not found.")

        # Verify ownership after acquiring the lock.
        current_owner = require_organization_roles(
            db=db,
            organization_id=organization_id,
            user_id=actor_user_id,
            allowed_roles={"owner"},
        )

        new_owner_user_id = transfer_data.new_owner_user_id

        if actor_user_id == new_owner_user_id:
            raise ValueError(
                "You are already the owner of this organization."
            )

        new_owner_membership = get_organization_membership(
            db=db,
            organization_id=organization_id,
            user_id=new_owner_user_id,
        )

        if new_owner_membership is None:
            raise ValueError(
                "The new owner must already be a member "
                "of the organization."
            )

        if new_owner_membership.role not in {"admin", "member"}:
            raise ValueError(
                "The selected member cannot become the new owner."
            )

        new_owner = db.get(User, new_owner_user_id)

        if new_owner is None:
            raise ValueError("User account not found.")

        if not new_owner.is_active:
            raise ValueError("The new owner account is inactive.")

        # Both role changes belong to the same transaction.
        current_owner.role = "admin"
        new_owner_membership.role = "owner"

        db.commit()
        db.refresh(new_owner_membership)

        return new_owner_membership, new_owner

    except Exception:
        # Release locks and undo pending changes on any failure.
        db.rollback()
        raise
